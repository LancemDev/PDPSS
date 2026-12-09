"""Gateway client tests with httpx.MockTransport: retries, idempotency,
Retry-After, exhaustion, partial rejection, stable batch keys."""

import httpx

from app import gateway, pipeline
from app.config import Settings
from app.models import PayrollRecord, RunException

CSV = """pin,gross_salary,period
A123456789B,30000,2026-09
A123456790C,85000,2026-09
P987654321Z,50000,2026-09
"""


def cfg(**overrides):
    base = Settings(
        database_url="sqlite://",
        gateway_base_url="http://gateway.test",
        gateway_max_attempts=3,
        gateway_batch_size=50,
        gateway_backoff_base_seconds=0.5,
        gateway_backoff_cap_seconds=30.0,
    )
    for k, v in overrides.items():
        setattr(base, k, v)
    return base


def make_run(db):
    return pipeline.process_csv(db, "payroll.csv", CSV)


def recording_handler(responder):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responder(request, len(seen))

    handler.seen = seen
    return handler


def ok_receipt(request):
    import json
    records = json.loads(request.content)["records"]
    return httpx.Response(
        200,
        json={
            "receipt_id": "mock-test",
            "accepted": [{"pin": r["pin"], "period": r["period"]} for r in records],
            "rejected": [],
        },
    )


def test_retry_503_then_success_reuses_same_key_and_respects_retry_after(db):
    run = make_run(db)
    sleeps = []

    def responder(request, attempt):
        if attempt == 1:
            return httpx.Response(503, json={"error": "try later"}, headers={"Retry-After": "2"})
        return ok_receipt(request)

    handler = recording_handler(responder)
    batches = gateway.submit_run(db, run.id, cfg(), transport=httpx.MockTransport(handler), sleeper=sleeps.append)

    assert len(batches) == 1
    batch = batches[0]
    assert batch.status == "sent" and batch.attempts == 2
    assert batch.receipt["receipt_id"] == "mock-test"
    keys = [r.headers["Idempotency-Key"] for r in handler.seen]
    assert keys[0] == keys[1] == batch.idempotency_key
    assert sleeps == [2.0]  # Retry-After honoured
    assert db.query(PayrollRecord).filter_by(submission_status="submitted").count() == 3


def test_exhausted_retries_mark_failed_and_keep_records_pending(db):
    run = make_run(db)
    sleeps = []
    handler = recording_handler(lambda req, n: httpx.Response(429, json={"error": "slow down"}))
    batches = gateway.submit_run(
        db, run.id, cfg(gateway_max_attempts=3), transport=httpx.MockTransport(handler), sleeper=sleeps.append
    )
    batch = batches[0]
    assert batch.status == "failed" and batch.attempts == 3
    assert batch.last_http_status == 429
    assert sleeps == [0.5, 1.0]  # exponential backoff, no sleep after last attempt
    assert db.query(PayrollRecord).filter_by(submission_status="pending").count() == 3


def test_400_is_not_retried(db):
    run = make_run(db)
    sleeps = []
    handler = recording_handler(lambda req, n: httpx.Response(400, json={"error": "bad payload"}))
    batches = gateway.submit_run(db, run.id, cfg(), transport=httpx.MockTransport(handler), sleeper=sleeps.append)
    assert batches[0].status == "failed" and batches[0].attempts == 1
    assert sleeps == []


def test_per_record_rejection_recorded_and_resubmit_skips_sent_batches(db):
    run = make_run(db)

    def responder(request, attempt):
        import json
        records = json.loads(request.content)["records"]
        good, bad = records[:-1], records[-1]
        return httpx.Response(
            200,
            json={
                "receipt_id": "mock-partial",
                "accepted": [{"pin": r["pin"], "period": r["period"]} for r in good],
                "rejected": [{"pin": bad["pin"], "period": bad["period"], "reason": "INVALID_PAYE"}],
            },
        )

    handler = recording_handler(responder)
    batches = gateway.submit_run(db, run.id, cfg(), transport=httpx.MockTransport(handler), sleeper=lambda s: None)
    assert batches[0].status == "partial"
    assert db.query(PayrollRecord).filter_by(submission_status="submitted").count() == 2
    assert db.query(PayrollRecord).filter_by(submission_status="rejected").count() == 1
    exc = db.query(RunException).filter_by(category="gateway_rejected").one()
    assert exc.reason == "INVALID_PAYE" and exc.run_id == run.id

    requests_before = len(handler.seen)
    gateway.submit_run(db, run.id, cfg(), transport=httpx.MockTransport(handler), sleeper=lambda s: None)
    assert len(handler.seen) == requests_before  # nothing re-sent


def test_batches_split_and_failed_resubmit_reuses_original_keys(db):
    run = make_run(db)
    failing = recording_handler(lambda req, n: httpx.Response(503, json={"error": "down"}))
    batches1 = gateway.submit_run(
        db, run.id, cfg(gateway_batch_size=2, gateway_max_attempts=1),
        transport=httpx.MockTransport(failing), sleeper=lambda s: None,
    )
    assert [b.record_count for b in batches1] == [2, 1]
    keys_first = [b.idempotency_key for b in batches1]

    succeeding = recording_handler(lambda req, n: ok_receipt(req))
    batches2 = gateway.submit_run(
        db, run.id, cfg(gateway_batch_size=2, gateway_max_attempts=1),
        transport=httpx.MockTransport(succeeding), sleeper=lambda s: None,
    )
    assert [b.idempotency_key for b in batches2] == keys_first
    assert all(b.status == "sent" for b in batches2)
    sent_keys = [r.headers["Idempotency-Key"] for r in succeeding.seen]
    assert sent_keys == keys_first
