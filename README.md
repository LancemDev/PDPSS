# PDPSS — Payroll Data Pipeline and Submission Service

A FastAPI + PostgreSQL backend that ingests a messy payroll CSV, cleans and
validates every row, stores clean rows idempotently, calculates monthly PAYE
with `Decimal` arithmetic, exposes the results over an API, and submits
batches to a mock tax-authority gateway with persisted idempotency keys and
safe retries.

## Quick start (exact commands, in order)

You need Python 3.11+, Docker, and `curl`.

### Terminal 1 — database, install, migrate

```bash
docker compose up -d postgres        # Postgres 16 on localhost:5433
cp .env.example .env                 # defaults already match docker-compose
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
                                     # fish: source .venv/bin/activate.fish
pip install -e ".[dev]"
alembic upgrade head                 # create tables via migration
```

### Terminal 2 — mock gateway

```bash
python mock_gateway.py --port 8001   # stdlib-only mock included in this repo
```

> The assessment pack's own `mock_gateway.py` can be run the same way
> instead. See **Swapping in the pack's files** below — the payload builder
> is isolated in one function.

### Terminal 1 — API

```bash
uvicorn app.main:app --reload --port 8000
```

Interactive docs: <http://127.0.0.1:8000/docs>

Dashboard (upload, runs, exceptions filter, employee lookup, report links):
<http://127.0.0.1:8000/dashboard> (also `/`, which redirects there)

### Terminal 3 — use it

```bash
# Upload + submit to gateway (submit=false ingests only)
curl -F file=@sample_data/payroll_sample.csv "http://127.0.0.1:8000/runs?submit=true"

curl http://127.0.0.1:8000/runs/1
curl http://127.0.0.1:8000/runs/1/exceptions
curl "http://127.0.0.1:8000/runs/1/exceptions?category=conflict"
curl http://127.0.0.1:8000/employees/A347712782A/summary   # PAYE by month
curl "http://127.0.0.1:8000/runs/1/report?format=html"     # data-quality report

# Re-submit a run (safe: sent batches skipped, failed batches reuse keys)
curl -X POST http://127.0.0.1:8000/runs/1/submit
```

Amounts in JSON responses are strings (`"15503.60"`) so cents are preserved
exactly — no float artefacts.

### Tests (one command)

```bash
python -m pytest -q
```

57 tests: calculation worked examples + band boundaries, every cleaning fix
and rejection reason, API/pipeline integration, dashboard/report rendering,
same-file-twice safety, and gateway retry/idempotency/`Retry-After`/
partial-rejection behaviour. Tests use a throwaway SQLite database (set in
`tests/conftest.py` before app import) so they are hermetic; the same models
run on PostgreSQL above.

### CLI alternative (no HTTP server needed)

```bash
python -m app.cli sample_data/payroll_sample.csv --submit --write-output output
```

### Docker alternative

```bash
docker compose up --build   # Postgres + API (app applies migrations on boot)
python mock_gateway.py      # gateway still runs on the host
```

## Full-run evidence in this repo

`output/run_1_summary.json` and `output/run_1_exceptions.csv` are the output
of one full run against PostgreSQL + the mock gateway on the supplied 64-row
sample:

- counts: `rows_read=64, loaded=47, rejected=11, duplicates_dropped=2, conflicts=4`
- 1 batch of 47 records, status `sent`, `attempts=2` (first attempt got the
  mock's simulated 503 + `Retry-After: 1`, retry with the **same**
  idempotency key succeeded), receipt stored, 47 accepted / 0 rejected.
- Re-uploading the same file afterwards: run 2 reports identical counts,
  `payroll_records` stays at 47 rows, gateway still has exactly 1 key seen —
  nothing is duplicated or re-submitted.

## API

| Endpoint | Purpose |
|---|---|
| `POST /runs?submit=true\|false` | Upload CSV, run pipeline, optionally submit (201 + run summary) |
| `GET /runs/{id}` | Run counts |
| `GET /runs` | List runs (newest first) |
| `GET /runs/{id}/exceptions?category=` | Every rejected/duplicate/conflicting/gateway-rejected row with line number, category, reason, raw row |
| `POST /runs/{id}/submit` | (Re)submit not-yet-sent batches |
| `GET /runs/{id}/report?format=html\|md` | Standalone data-quality report: counts chart, reasons breakdown, full exception table (print-ready HTML or Markdown; `download=true` to attach) |
| `GET /employees/{pin}/summary` | PAYE and gross by month + totals (PIN case-insensitive) |
| `GET /health` | Liveness |

The HTML dashboard at `/dashboard` is a thin client over these same endpoints
(upload, runs list, run counts, exceptions with category filter, re-submit,
employee lookup, report links). It is a single dependency-free page served by
the API — no Jinja templates, build step, or second process. The dashboard and
reports use the Kikin visual system (Forest Ink, Paper Cream, Meadow accent,
condensed display type).

## Design

```
CSV ─► cleaning ─► validation ─► classify ─► PAYE calc ─► Postgres ─► batches ─► gateway
              (pure)          (pure)       (pure)     runs/exceptions/   (persisted
                                                    records (unique        keys first)
                                                    pin+period)
```

- **`app/tax_rules.py`** — every rate/cap/band as data in one module. A rule
  change is a one-file edit.
- **`app/calculation.py`** — pure `Decimal` function. Order matters and
  matches the brief's examples to the cent: round each deduction (half-up)
  first, taxable pay from the rounded deductions (floored at 0), marginal
  bands, personal relief, PAYE floored at 0.
- **`app/cleaning.py`** — pure functions; fixes only what's unambiguous
  (trim, uppercase PIN, strip `KES`/commas/spaces, period formats
  `2026-09`, `09/2026`, `Aug 2026`, `August 2026` → `YYYY-MM`), collects
  *all* validation reasons per row instead of failing on the first.
- **`app/pipeline.py`** — header-alias mapping (`KRA PIN`, `Gross Salary`,
  …), classification (rejected / duplicate-identical / conflict), then one
  transaction persisting run + exceptions + records. Payroll records are
  upserted against a **unique `(pin, period)` constraint**, so re-runs
  cannot duplicate rows at the database level.
- **`app/gateway.py`** — batches (default 50) are created with a
  deterministic idempotency key derived from run + batch index + record
  fingerprint and **persisted before sending**. Retries only on 429/503/
  network errors, reusing the same key, honouring `Retry-After` (capped at
  30s) or exponential backoff, max 5 attempts per submit call (cumulative
  attempt count is stored). Other 4xx are recorded as failed, not retried.
  Receipts are stored per batch; per-record gateway rejections become
  `run_exceptions` rows (`gateway_rejected`) — nothing is lost.
- **`app/dashboard.py` / `app/report.py`** — dependency-free HTML surfaces:
  the `/dashboard` client and a print-ready per-run data-quality report (also
  Markdown). Both read the same run/exception rows the API exposes, including
  the counts chart and reasons breakdown.
- **Database** (`app/models.py`): `runs`, `run_exceptions`,
  `payroll_records` (money as `NUMERIC(12,2)`), `submission_batches`,
  `submission_batch_records` (stable batch membership, so keys never shift
  on resubmit). Schema via Alembic (`migrations/`).

### Counting contract

Per run: `rows_read = loaded + rejected + duplicates_dropped + conflicts`.
`conflicts` counts **rows** in conflict groups (a 2-row conflict contributes
2 and loads 0 — we never guess between differing salaries). `loaded` is the
number of unique valid non-conflicting rows accepted from the file; a re-run
of the same file therefore reports the same counts while inserting zero new
records.

## Assumptions

- Header names may vary: normalised (lowercase, no spaces/underscores) and
  mapped through aliases — `pin|krapin|taxpin|employeepin`,
  `gross|grosssalary|grosspay|salary|amount`, `period|payperiod|taxperiod|month|paymonth`.
  Missing required columns → 400 with the missing names.
- Line numbers: header is line 1, first data row is line 2. Blank lines are
  skipped and not counted in `rows_read`. Every non-loaded row is stored as
  an exception with its raw values.
- PIN validity follows the brief (A or P, 9 digits, capital letter) *after*
  uppercasing/trimming — lowercase PINs are a safe fix, everything else is
  rejected. Period must be a real month in 2026 after normalisation.
- If a *later* file contains a different salary for an existing `(pin,
  period)`, the record is updated, recalculated, and marked `pending` again
  for submission. Within one file, differing salaries are conflicts (above).
- Gateway contract (from the brief, as the pack's `mock_gateway.py` was not
  in the workspace when this was built): `POST /v1/returns/batch` with
  `Idempotency-Key`, JSON body `{"run_id":…, "records":[{pin, period,
  gross_salary, nssf, shif, housing_levy, taxable_pay, tax_before_relief,
  paye}]}` with amounts as strings, receipt JSON with `accepted`/`rejected`
  lists. The included `mock_gateway.py` implements exactly this, including
  simulated 503/429 and idempotent replay by key.
- Upload is synchronous (the file is small); gateway submission happens
  after the run is committed, so a gateway outage never loses payroll data.
  Use `POST /runs/{id}/submit` to retry later.
- Default gateway URL is `http://127.0.0.1:8001` (not `localhost` — on some
  systems `localhost` resolves to IPv6 `::1` first and the client gets
  connection refused; this bit during development and is now fixed).

## Swapping in the pack's files

1. **Sample CSV**: the included `sample_data/payroll_sample.csv` is the
   supplied file. Swapping in another one is a drop-in; if its headers differ
   from the aliases above, add them to `HEADER_ALIASES` in `app/pipeline.py`.
2. **Mock gateway**: run theirs (`python mock_gateway.py`) instead of the
   included one. If its expected payload/receipt fields differ, adjust the
   single `_record_payload` builder (and, if needed, receipt parsing in
   `_apply_receipt`) in `app/gateway.py`. Retry/idempotency semantics are
   unchanged.

The included `sample_data/payroll_sample.csv` is the supplied 64-row file.
A fresh database run on it reports 47 loaded / 11 rejected / 2 duplicates /
4 conflicts. `scripts/generate_sample.py` built the earlier synthetic sample;
the saved `output/` artifacts now come from the supplied file.

## Project structure

```
app/
  main.py        FastAPI app factory + lifespan
  routes.py      HTTP endpoints only
  pipeline.py    CSV parsing, classification, persistence
  cleaning.py    pure cleaning/validation
  calculation.py pure PAYE breakdown
  tax_rules.py   all rates/bands/caps as config data
  gateway.py     batching, idempotency, retries, receipts
  models.py      SQLAlchemy models (Postgres NUMERIC money)
  database.py    engine/session
  config.py      env-based settings
  schemas.py     response models
  dashboard.py   single-page HTML dashboard served at /dashboard
  report.py      per-run HTML/Markdown data-quality report
  cli.py         command-line runner + output artifacts
mock_gateway.py  stdlib-only mock gateway (pack-compatible contract)
migrations/      Alembic initial schema
sample_data/     supplied 64-row sample
output/          one full run's summary + exceptions
tests/           57 tests (calc, cleaning, API, reports, gateway)
scripts/         sample generator
```

## What I'd do next (deliberately out of scope for the timebox)

1. **Hardening** — auth and rate limits on upload/submit endpoints.
2. **Scale** — background queue for large files; dead-letter replay for
   exhausted gateway batches.
3. **Observability** — structured JSON logs + metrics; pagination/filtering on
   the exceptions endpoint.
4. **Audit** — per-record submission history (who sent what, when, receipt).
5. **CI** — pytest + a Postgres-backed smoke test in GitHub Actions.
6. **Delivery** — scheduled report generation + email/Slack.

## How I worked

- Built with AI pair-programming (OpenCode/Muse) for planning, drafting,
  tests and debugging — including catching a real bug where exhausted gateway
  batches could never be re-submitted.
- Every behaviour was verified locally: 57 passing tests plus a live
  PostgreSQL + mock-gateway run, with the artifacts saved in `output/`.
- I can explain and change any part of the code live; commits are small and
  stepwise (`git log --oneline`).
