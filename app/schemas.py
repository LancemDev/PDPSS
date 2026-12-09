"""API response schemas. Amounts are Decimal end-to-end."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    status: str
    rows_read: int
    loaded: int
    rejected: int
    duplicates_dropped: int
    conflicts: int
    error: str | None = None
    created_at: datetime
    finished_at: datetime | None = None


class ExceptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    line_number: int | None
    category: str
    reason: str
    pin: str | None
    period: str | None
    raw: dict


class EmployeeMonth(BaseModel):
    period: str
    gross_salary: Decimal
    paye: Decimal


class EmployeeSummary(BaseModel):
    pin: str
    months: list[EmployeeMonth]
    total_paye: Decimal
    total_gross: Decimal


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    batch_index: int
    idempotency_key: str
    status: str
    record_count: int
    attempts: int
    last_http_status: int | None = None
    last_error: str | None = None
    receipt: dict | None = None


class SubmitOut(BaseModel):
    run_id: int
    batches: list[BatchOut]
