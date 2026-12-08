"""Import CSV files: validate every row, clean it, load the good ones,
and record each bad one with the exact reason. Re-running an import is
safe: rows whose id already exists are counted as duplicates, not re-added.
"""
import csv
import json
import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from insightflow.logging_setup import log_event
from insightflow.models import Expense, ImportRun, Job, RejectedRow

log = logging.getLogger(__name__)

ALLOWED = {
    "customer_type": {"residential", "commercial"},
    "service": {"repair", "maintenance", "install"},
    "status": {"completed", "cancelled"},
}
EXPENSE_CATEGORIES = {"rent", "fuel", "advertising", "software", "insurance", "other"}


class RowError(ValueError):
    pass


def _text(row, key, lower=False):
    v = (row.get(key) or "").strip()
    if not v:
        raise RowError(f"{key} is missing")
    return v.lower() if lower else v


def _date(row, key):
    v = _text(row, key)
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise RowError(f"{key} '{v}' is not a valid YYYY-MM-DD date")
    if d > date.today():
        raise RowError(f"{key} {d} is in the future")
    return d


def _money(row, key):
    v = _text(row, key).replace("$", "").replace(",", "")
    try:
        m = Decimal(v)
    except InvalidOperation:
        raise RowError(f"{key} '{v}' is not a number")
    if m < 0:
        raise RowError(f"{key} {m} is negative")
    return m.quantize(Decimal("0.01"))


def clean_job(row: dict) -> dict:
    out = {"job_id": _text(row, "job_id").upper(), "job_date": _date(row, "job_date"),
           "technician": _text(row, "technician"), "lead_source": _text(row, "lead_source", True),
           "revenue": _money(row, "revenue"), "cost": _money(row, "cost")}
    for key, allowed in ALLOWED.items():
        v = _text(row, key, lower=True)
        if v not in allowed:
            raise RowError(f"{key} '{v}' is not one of {sorted(allowed)}")
        out[key] = v
    if out["status"] == "cancelled" and out["revenue"] > 0:
        raise RowError("cancelled job cannot have revenue")
    return out


def clean_expense(row: dict) -> dict:
    cat = _text(row, "category", lower=True)
    if cat not in EXPENSE_CATEGORIES:
        raise RowError(f"category '{cat}' is not one of {sorted(EXPENSE_CATEGORIES)}")
    return {"expense_id": _text(row, "expense_id").upper(),
            "expense_date": _date(row, "expense_date"), "category": cat,
            "amount": _money(row, "amount")}


KINDS = {"jobs": (Job, "job_id", clean_job), "expenses": (Expense, "expense_id", clean_expense)}


def import_csv(db: Session, path: Path, kind: str) -> ImportRun:
    model, key, cleaner = KINDS[kind]
    run = ImportRun(source=str(path), kind=kind)
    db.add(run)
    db.flush()
    try:
        existing = set(db.scalars(select(getattr(model, key))))
        with path.open(newline="") as f:
            for line, row in enumerate(csv.DictReader(f), start=2):
                run.rows_read += 1
                try:
                    clean = cleaner(row)
                except RowError as e:
                    run.rows_rejected += 1
                    db.add(RejectedRow(import_run_id=run.id, line_number=line,
                                       raw=json.dumps(row), reason=str(e)))
                    continue
                if clean[key] in existing:
                    run.rows_duplicate += 1
                    continue
                existing.add(clean[key])
                db.add(model(**clean))
                run.rows_loaded += 1
        run.status = "ok"
    except Exception as e:  # file missing, unreadable, DB error...
        db.rollback()
        db.add(run)
        run.status, run.error = "failed", f"{type(e).__name__}: {e}"
        log.exception("import failed", extra={"extra_fields": {"source": str(path)}})
    db.commit()
    log_event(log, "import finished", kind=kind, source=str(path), status=run.status,
              read=run.rows_read, loaded=run.rows_loaded, duplicate=run.rows_duplicate,
              rejected=run.rows_rejected)
    return run
