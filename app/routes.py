"""HTTP layer only: translate requests, call services, shape responses."""

import logging
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app import gateway, pipeline
from app.cleaning import normalize_pin
from app.database import get_db
from app.models import PayrollRecord, Run, RunException
from app.schemas import BatchOut, EmployeeMonth, EmployeeSummary, ExceptionOut, RunOut, SubmitOut

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post("/runs", response_model=RunOut, status_code=201)
async def upload_run(
    file: UploadFile = File(...),
    submit: bool = Query(True, description="Submit batches to the gateway after ingest"),
    db: Session = Depends(get_db),
) -> Run:
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="File is not valid UTF-8 text") from None
    try:
        run = pipeline.process_csv(db, file.filename or "upload.csv", text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if submit:
        # Gateway problems never lose the persisted run: batch outcomes
        # are recorded on submission_batches rows.
        gateway.submit_run(db, run.id)
        db.refresh(run)
    return run


@router.post("/runs/{run_id}/submit", response_model=SubmitOut)
def submit_run(run_id: int, db: Session = Depends(get_db)) -> SubmitOut:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    batches = gateway.submit_run(db, run_id)
    return SubmitOut(run_id=run_id, batches=[BatchOut.model_validate(b) for b in batches])


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: int, db: Session = Depends(get_db)) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/runs", response_model=list[RunOut])
def list_runs(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)) -> list[Run]:
    return db.query(Run).order_by(Run.id.desc()).limit(limit).all()


@router.get("/runs/{run_id}/exceptions", response_model=list[ExceptionOut])
def get_exceptions(
    run_id: int,
    category: str | None = Query(None, description="rejected|duplicate|conflict|gateway_rejected"),
    db: Session = Depends(get_db),
) -> list[RunException]:
    if db.get(Run, run_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")
    query = db.query(RunException).filter_by(run_id=run_id)
    if category:
        query = query.filter_by(category=category)
    return query.order_by(RunException.line_number.asc().nulls_last(), RunException.id.asc()).all()


@router.get("/employees/{pin}/summary", response_model=EmployeeSummary)
def employee_summary(pin: str, db: Session = Depends(get_db)) -> EmployeeSummary:
    cleaned_pin = normalize_pin(pin)
    records = (
        db.query(PayrollRecord)
        .filter_by(pin=cleaned_pin)
        .order_by(PayrollRecord.period.asc())
        .all()
    )
    if not records:
        raise HTTPException(status_code=404, detail="Employee not found")
    return EmployeeSummary(
        pin=cleaned_pin,
        months=[
            EmployeeMonth(period=r.period, gross_salary=r.gross_salary, paye=r.paye)
            for r in records
        ],
        total_paye=sum((r.paye for r in records), Decimal("0")),
        total_gross=sum((r.gross_salary for r in records), Decimal("0")),
    )
