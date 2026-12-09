"""Submission to the mock tax-authority gateway.

Contract (from the brief): POST {base}/v1/returns/batch with an
Idempotency-Key header; gateway may answer 429/503. Our client:

- persists a deterministic idempotency key + batch membership BEFORE the
  first send, and reuses the same key on every retry/re-submit;
- retries only 429/503/network errors, respecting Retry-After
  (capped), else exponential backoff, up to a configured max attempts;
- does not retry other 4xx — that batch is recorded as failed;
- stores the receipt per batch; per-record rejections become
  RunException rows (category=gateway_rejected), never dropped;
- skips batches already sent/partial on re-submit.
"""

import hashlib
import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, settings as default_settings
from app.models import PayrollRecord, RunException, SubmissionBatch, SubmissionBatchRecord

logger = logging.getLogger(__name__)


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        pass
    return None


def _record_payload(record: PayrollRecord) -> dict:
    # Amounts as strings: preserves cents exactly, no float artefacts.
    return {
        "pin": record.pin,
        "period": record.period,
        "gross_salary": str(record.gross_salary),
        "nssf": str(record.nssf),
        "shif": str(record.shif),
        "housing_levy": str(record.housing_levy),
        "taxable_pay": str(record.taxable_pay),
        "tax_before_relief": str(record.tax_before_relief),
        "paye": str(record.paye),
    }


def _ensure_batches(db: Session, run_id: int, cfg: Settings) -> list[SubmissionBatch]:
    existing = (
        db.query(SubmissionBatch)
        .filter_by(run_id=run_id)
        .order_by(SubmissionBatch.batch_index.asc())
        .all()
    )
    if existing:
        return existing

    records = (
        db.query(PayrollRecord)
        .filter_by(source_run_id=run_id)
        .filter(PayrollRecord.submission_status.in_(["pending", "failed"]))
        .order_by(PayrollRecord.pin.asc(), PayrollRecord.period.asc())
        .all()
    )
    batches: list[SubmissionBatch] = []
    for index, start in enumerate(range(0, len(records), cfg.gateway_batch_size)):
        chunk = records[start : start + cfg.gateway_batch_size]
        fingerprint = ",".join(f"{r.pin}:{r.period}:{r.paye}" for r in chunk)
        key = hashlib.sha256(f"run:{run_id}:batch:{index}:{fingerprint}".encode()).hexdigest()
        batch = SubmissionBatch(
            run_id=run_id,
            batch_index=index,
            idempotency_key=f"pdpss-{key}",
            status="pending",
            record_count=len(chunk),
        )
        db.add(batch)
        db.flush()
        for record in chunk:
            db.add(SubmissionBatchRecord(batch_id=batch.id, record_id=record.id))
        batches.append(batch)
    db.commit()
    return batches


def _batch_records(db: Session, batch: SubmissionBatch) -> list[PayrollRecord]:
    return (
        db.query(PayrollRecord)
        .join(SubmissionBatchRecord, SubmissionBatchRecord.record_id == PayrollRecord.id)
        .filter(SubmissionBatchRecord.batch_id == batch.id)
        .order_by(PayrollRecord.pin.asc(), PayrollRecord.period.asc())
        .all()
    )


def _apply_receipt(db: Session, batch: SubmissionBatch, receipt: dict) -> None:
    records = _batch_records(db, batch)
    rejected_by_key: dict[str, str] = {}
    for item in receipt.get("rejected") or []:
        if isinstance(item, dict):
            rejected_by_key[f"{item.get('pin')}|{item.get('period')}"] = str(
                item.get("reason") or "GATEWAY_REJECTED"
            )
    accepted_keys: set[str] = set()
    for item in receipt.get("accepted") or []:
        if isinstance(item, dict):
            accepted_keys.add(f"{item.get('pin')}|{item.get('period')}")
        elif isinstance(item, str):
            accepted_keys.add(item)

    any_rejected = False
    for record in records:
        key = f"{record.pin}|{record.period}"
        if key in rejected_by_key:
            record.submission_status = "rejected"
            any_rejected = True
            db.add(
                RunException(
                    run_id=batch.run_id,
                    line_number=None,
                    category="gateway_rejected",
                    reason=rejected_by_key[key],
                    pin=record.pin,
                    period=record.period,
                    raw=_record_payload(record),
                )
            )
        elif accepted_keys and key not in accepted_keys and not key.split("|")[0] in accepted_keys:
            record.submission_status = "rejected"
            any_rejected = True
            db.add(
                RunException(
                    run_id=batch.run_id,
                    line_number=None,
                    category="gateway_rejected",
                    reason="GATEWAY_NOT_ACCEPTED",
                    pin=record.pin,
                    period=record.period,
                    raw=_record_payload(record),
                )
            )
        else:
            record.submission_status = "submitted"
    batch.status = "partial" if any_rejected else "sent"
    batch.receipt = receipt
    batch.last_error = None


def submit_run(
    db: Session,
    run_id: int,
    cfg: Settings | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[SubmissionBatch]:
    """Submit all not-yet-sent batches for a run. Safe to call repeatedly."""
    cfg = cfg or default_settings
    batches = _ensure_batches(db, run_id, cfg)
    if not batches:
        return batches

    with httpx.Client(
        base_url=cfg.gateway_base_url,
        timeout=cfg.gateway_timeout_seconds,
        transport=transport,
    ) as client:
        for batch in batches:
            if batch.status in ("sent", "partial"):
                continue
            records = _batch_records(db, batch)
            payload = {"run_id": run_id, "records": [_record_payload(r) for r in records]}
            headers = {"Idempotency-Key": batch.idempotency_key}

            # Max attempts applies per submit_run call (so a failed batch
            # can be re-submitted later); batch.attempts stays cumulative.
            tries = 0
            while tries < cfg.gateway_max_attempts:
                tries += 1
                batch.attempts += 1
                db.commit()  # attempt + key durable before sending
                try:
                    response = client.post("/v1/returns/batch", json=payload, headers=headers)
                except httpx.HTTPError as exc:  # timeouts, connect errors: retryable
                    batch.last_http_status = None
                    batch.last_error = f"{type(exc).__name__}: {exc}"
                    db.commit()
                    if tries < cfg.gateway_max_attempts:
                        sleeper(_backoff(cfg, tries, None))
                    continue

                batch.last_http_status = response.status_code
                if 200 <= response.status_code < 300:
                    try:
                        receipt = response.json()
                        if not isinstance(receipt, dict):
                            receipt = {"body": receipt}
                    except ValueError:
                        receipt = {"body": response.text}
                    _apply_receipt(db, batch, receipt)
                    db.commit()
                    logger.info("batch sent run=%s batch=%s attempts=%s", run_id, batch.id, batch.attempts)
                    break

                batch.last_error = f"HTTP {response.status_code}: {response.text[:500]}"
                db.commit()
                if response.status_code in (429, 503):
                    if tries < cfg.gateway_max_attempts:
                        sleeper(_backoff(cfg, tries, response))
                    continue
                batch.status = "failed"  # other 4xx/5xx: record, do not retry
                db.commit()
                break
            else:
                batch.status = "failed"
                db.commit()
            if batch.status not in ("sent", "partial", "failed"):
                batch.status = "failed"
                db.commit()
    for batch in batches:
        db.refresh(batch)
    return batches


def _backoff(cfg: Settings, attempt: int, response: httpx.Response | None) -> float:
    if response is not None:
        retry_after = _retry_after_seconds(response)
        if retry_after is not None:
            return min(retry_after, cfg.gateway_backoff_cap_seconds)
    return min(cfg.gateway_backoff_base_seconds * (2 ** (attempt - 1)), cfg.gateway_backoff_cap_seconds)
