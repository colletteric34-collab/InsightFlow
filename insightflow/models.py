"""Tables. Every row of business data is SIMULATED (see generate.py)."""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from insightflow.db import Base


class Job(Base):
    """One HVAC service job (repair, install or maintenance visit)."""
    __tablename__ = "jobs"
    job_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    job_date: Mapped[date] = mapped_column(Date, index=True)
    customer_type: Mapped[str] = mapped_column(String(20))   # residential / commercial
    service: Mapped[str] = mapped_column(String(20))         # repair / install / maintenance
    technician: Mapped[str] = mapped_column(String(50))
    lead_source: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))          # completed / cancelled
    revenue: Mapped[float] = mapped_column(Numeric(10, 2))
    cost: Mapped[float] = mapped_column(Numeric(10, 2))      # parts + labor


class Expense(Base):
    """Overhead costs that are not tied to one job (rent, fuel, ads...)."""
    __tablename__ = "expenses"
    expense_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    expense_date: Mapped[date] = mapped_column(Date, index=True)
    category: Mapped[str] = mapped_column(String(30))
    amount: Mapped[float] = mapped_column(Numeric(10, 2))


class ImportRun(Base):
    """One run of the importer: what file, how many rows kept/rejected."""
    __tablename__ = "import_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))            # jobs / expenses
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    rows_loaded: Mapped[int] = mapped_column(Integer, default=0)
    rows_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="running")  # ok / failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class RejectedRow(Base):
    """A bad input row and exactly why it was rejected (for auditing)."""
    __tablename__ = "rejected_rows"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_run_id: Mapped[int] = mapped_column(ForeignKey("import_runs.id"), index=True)
    line_number: Mapped[int] = mapped_column(Integer)
    raw: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(300))
