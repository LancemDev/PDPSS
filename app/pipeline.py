"""Ingest pipeline: CSV text -> cleaned/validated/classified rows -> DB.

Counting contract (per run, documented in README):
    rows_read = loaded + rejected + duplicates_dropped + conflicts
where ``conflicts`` counts *rows* in conflict groups (a group of 2 rows
with different salaries contributes 2 and loads 0), and ``loaded`` is the
number of unique valid non-conflicting rows accepted from the file.
Re-running the same file reproduces the same counts and creates no new
payroll_records (unique pin+period constraint + upsert below).

Pipeline steps (see process_csv):
  1. parse CSV + map header aliases (parse_csv_text)
  2. clean + validate each row (clean_and_validate_row)
  3. classify: rejected / duplicate / conflict / candidate (classify_rows)
  4. persist: run + exceptions, then calculate PAYE and upsert records
  5. return run with counts (gateway submission is a separate step)
"""

import csv
import io
import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.calculation import calculate_paye
from app.cleaning import CleanedRow, clean_and_validate_row
from app.models import PayrollRecord, Run, RunException, utcnow

logger = logging.getLogger(__name__)

# Header aliases -> canonical field. Normalised by lowercasing and
# dropping spaces/underscores, so "Gross Salary", "gross_salary" and
# "KRA PIN" all map. This makes ingestion robust to the exact sample
# file supplied later without code changes.
HEADER_ALIASES = {
    "pin": "pin",
    "krapin": "pin",
    "taxpin": "pin",
    "employeepin": "pin",
    "taxpinno": "pin",
    "krapinno": "pin",
    "gross": "gross_salary",
    "grosssalary": "gross_salary",
    "grosspay": "gross_salary",
    "salary": "gross_salary",
    "amount": "gross_salary",
    "period": "period",
    "payperiod": "period",
    "taxperiod": "period",
    "month": "period",
    "paymonth": "period",
}


def _normalise_header(header: str) -> str:
    return header.strip().lower().replace(" ", "").replace("_", "").replace("-", "")


def parse_csv_text(text: str) -> list[tuple[int, dict]]:
    """Return [(line_number, canonical_raw_row)]. Line 1 is the header.

    Blank lines are skipped and not counted as rows read.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("MISSING_HEADER: file has no header row")

    mapping: dict[str, str] = {}
    for original in reader.fieldnames:
        if original is None:
            continue
        canonical = HEADER_ALIASES.get(_normalise_header(original))
        if canonical:
            mapping[original] = canonical
    missing = {"pin", "gross_salary", "period"} - set(mapping.values())
    if missing:
        raise ValueError(f"MISSING_COLUMNS:{','.join(sorted(missing))}")

    rows: list[tuple[int, dict]] = []
    for line_number, raw_row in enumerate(reader, start=2):
        values = [v for v in raw_row.values() if v not in (None, "")]
        if not values:
            continue  # blank line
        canonical_row = {
            mapping.get(key, key): (value if value is not None else "")
            for key, value in raw_row.items()
            if key is not None
        }
        rows.append((line_number, canonical_row))
    return rows


@dataclass
class Classification:
    candidates: list[CleanedRow]      # unique valid rows to load (first wins)
    rejected: list[CleanedRow]
    duplicates: list[CleanedRow]      # identical repeats dropped
    conflicts: list[CleanedRow]       # all rows of conflicting groups


def classify_rows(cleaned: list[CleanedRow]) -> Classification:
    """Pure classification step: rejected / duplicate / conflict / candidate."""
    rejected = [r for r in cleaned if not r.is_valid]
    valid = [r for r in cleaned if r.is_valid]

    groups: dict[tuple[str, str], list[CleanedRow]] = {}
    for row in valid:
        groups.setdefault((row.pin, row.period), []).append(row)

    candidates: list[CleanedRow] = []
    duplicates: list[CleanedRow] = []
    conflicts: list[CleanedRow] = []
    for group in groups.values():
        salaries = {r.gross_salary for r in group}
        if len(salaries) > 1:
            conflicts.extend(group)          # do not guess: load none
        else:
            candidates.append(group[0])       # keep first
            duplicates.extend(group[1:])      # log the repeats

    candidates.sort(key=lambda r: r.line_number)
    return Classification(candidates, rejected, duplicates, conflicts)


def _add_exception(db: Session, run_id: int, category: str, row: CleanedRow, reason: str) -> None:
    db.add(
        RunException(
            run_id=run_id,
            line_number=row.line_number,
            category=category,
            reason=reason,
            pin=row.pin,
            period=row.period,
            raw={str(k): (str(v) if v is not None else None) for k, v in row.raw.items()},
        )
    )


def process_csv(db: Session, filename: str, text: str) -> Run:
    """Run the full ingest pipeline for one file and persist everything.

    One transaction for the run: either the run, its exceptions and its
    loaded records are all committed, or none are.
    """
    run = Run(filename=filename, status="processing")
    db.add(run)
    db.flush()

    # STEP 1 — parse CSV and map headers to canonical fields.
    try:
        parsed = parse_csv_text(text)
    except ValueError as exc:
        run.status = "failed"
        run.error = str(exc)
        run.finished_at = utcnow()
        db.commit()
        raise

    # STEP 2 — clean what is safely fixable and collect validation reasons.
    cleaned = [clean_and_validate_row(line, raw) for line, raw in parsed]

    # STEP 3 — classify each row: rejected, duplicate, conflict, or candidate.
    result = classify_rows(cleaned)

    # STEP 4a — persist every non-loaded row with its reason (no silent drops).
    for row in result.rejected:
        _add_exception(db, run.id, "rejected", row, ";".join(row.reasons))
    for row in result.duplicates:
        _add_exception(db, run.id, "duplicate", row, "DUPLICATE_IDENTICAL_ROW")
    salaries_by_key = {}
    for row in result.conflicts:
        salaries_by_key.setdefault((row.pin, row.period), set()).add(str(row.gross_salary))
    for row in result.conflicts:
        amounts = ",".join(sorted(salaries_by_key[(row.pin, row.period)]))
        _add_exception(db, run.id, "conflict", row, f"CONFLICTING_SALARIES:{amounts}")

    for row in result.candidates:
        # STEP 4b — calculate PAYE from gross (pure Decimal function).
        calc = calculate_paye(row.gross_salary)
        existing = (
            db.query(PayrollRecord)
            .filter_by(pin=row.pin, period=row.period)
            .one_or_none()
        )
        if existing is None:
            # STEP 4c — insert new record (unique pin+period protects reruns).
            db.add(
                PayrollRecord(
                    pin=row.pin,
                    period=row.period,
                    gross_salary=calc.gross_salary,
                    nssf=calc.nssf,
                    shif=calc.shif,
                    housing_levy=calc.housing_levy,
                    taxable_pay=calc.taxable_pay,
                    tax_before_relief=calc.tax_before_relief,
                    paye=calc.paye,
                    source_run_id=run.id,
                    submission_status="pending",
                )
            )
        else:
            # Idempotent re-run: same pin+period+salary changes nothing.
            # A genuinely different salary in a later file updates the
            # record and marks it pending again for (re)submission.
            changed = existing.gross_salary != calc.gross_salary
            existing.gross_salary = calc.gross_salary
            existing.nssf = calc.nssf
            existing.shif = calc.shif
            existing.housing_levy = calc.housing_levy
            existing.taxable_pay = calc.taxable_pay
            existing.tax_before_relief = calc.tax_before_relief
            existing.paye = calc.paye
            existing.source_run_id = run.id
            if changed:
                existing.submission_status = "pending"

    run.rows_read = len(cleaned)
    run.loaded = len(result.candidates)
    run.rejected = len(result.rejected)
    run.duplicates_dropped = len(result.duplicates)
    run.conflicts = len(result.conflicts)
    run.status = "completed"
    run.finished_at = utcnow()
    db.commit()
    db.refresh(run)

    logger.info(
        "run completed run_id=%s file=%s read=%s loaded=%s rejected=%s duplicates=%s conflicts=%s",
        run.id, filename, run.rows_read, run.loaded, run.rejected,
        run.duplicates_dropped, run.conflicts,
    )
    return run
