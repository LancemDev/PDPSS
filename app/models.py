"""SQLAlchemy models.

Design notes:
- Money is NUMERIC(12,2) in Postgres, Decimal in Python. Never float.
- payroll_records has a unique (pin, period) constraint: re-running the
  same file cannot create duplicates at the database level.
- Exceptions and submission batches are first-class rows: rejected data
  and gateway outcomes are stored, never dropped.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(32), default="processing")
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    loaded: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_dropped: Mapped[int] = mapped_column(Integer, default=0)
    conflicts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    exceptions: Mapped[list["RunException"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    batches: Mapped[list["SubmissionBatch"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class RunException(Base):
    """One non-loaded row (or gateway-rejected record) with its reason."""

    __tablename__ = "run_exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    line_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category: Mapped[str] = mapped_column(String(32), index=True)  # rejected|duplicate|conflict|gateway_rejected
    reason: Mapped[str] = mapped_column(Text)
    pin: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    period: Mapped[str | None] = mapped_column(String(7), nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="exceptions")


class PayrollRecord(Base):
    __tablename__ = "payroll_records"
    __table_args__ = (UniqueConstraint("pin", "period", name="uq_payroll_pin_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pin: Mapped[str] = mapped_column(String(32), index=True)
    period: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    gross_salary: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    nssf: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    shif: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    housing_levy: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    taxable_pay: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax_before_relief: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    paye: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    source_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("runs.id"), nullable=True, index=True
    )
    submission_status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SubmissionBatch(Base):
    """One gateway batch. The idempotency key is persisted BEFORE sending,
    so retries (including a later re-submit call) reuse the same key."""

    __tablename__ = "submission_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    batch_index: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending|sent|partial|failed
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    run: Mapped[Run] = relationship(back_populates="batches")


class SubmissionBatchRecord(Base):
    """Stable batch membership, so batch indexes/keys never shift on retry."""

    __tablename__ = "submission_batch_records"
    __table_args__ = (
        UniqueConstraint("batch_id", "record_id", name="uq_batch_record"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("submission_batches.id"), index=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("payroll_records.id"), index=True)
