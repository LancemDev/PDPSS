"""CLI runner (extra): python -m app.cli FILE [--submit] [--write-output DIR]

Prints the run summary as JSON. With --write-output it also saves
<summary>.json and exceptions.csv for the run — the same artifacts the
API exposes, kept in the repo as evidence of one full run.
"""

import argparse
import csv
import json
import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app import gateway, pipeline
from app.database import SessionLocal, init_db
from app.schemas import BatchOut, RunOut
from app.models import RunException


def write_output(db: Session, run_id: int, out_dir: Path) -> None:
    from app.models import Run

    run = db.get(Run, run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = RunOut.model_validate(run).model_dump(mode="json")
    batches = (
        db.query(gateway.SubmissionBatch).filter_by(run_id=run_id).order_by(gateway.SubmissionBatch.batch_index).all()
    )
    summary["batches"] = [BatchOut.model_validate(b).model_dump(mode="json") for b in batches]
    (out_dir / f"run_{run_id}_summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    exceptions = (
        db.query(RunException).filter_by(run_id=run_id).order_by(RunException.line_number.asc().nulls_last(), RunException.id).all()
    )
    with (out_dir / f"run_{run_id}_exceptions.csv").open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["line_number", "category", "reason", "pin", "period", "raw"])
        for exc in exceptions:
            writer.writerow([exc.line_number, exc.category, exc.reason, exc.pin, exc.period, json.dumps(exc.raw)])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Run the payroll pipeline on a CSV file.")
    parser.add_argument("file")
    parser.add_argument("--submit", action="store_true", help="Also submit batches to the gateway")
    parser.add_argument("--write-output", metavar="DIR", help="Write summary JSON + exceptions CSV here")
    args = parser.parse_args()

    init_db()
    text = Path(args.file).read_text(encoding="utf-8-sig")
    db = SessionLocal()
    try:
        run = pipeline.process_csv(db, Path(args.file).name, text)
        summary = RunOut.model_validate(run).model_dump(mode="json")
        if args.submit:
            batches = gateway.submit_run(db, run.id)
            summary["batches"] = [BatchOut.model_validate(b).model_dump(mode="json") for b in batches]
            db.refresh(run)
            summary = RunOut.model_validate(run).model_dump(mode="json") | {"batches": summary["batches"]}
        if args.write_output:
            write_output(db, run.id, Path(args.write_output))
        print(json.dumps(summary, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
