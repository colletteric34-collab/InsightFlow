from datetime import date

from sqlalchemy import func, select

from insightflow.generate import generate
from insightflow.ingest import RowError, clean_job, import_csv
from insightflow.models import Expense, Job, RejectedRow

GOOD = {"job_id": "j1", "job_date": "2026-01-05", "customer_type": " Residential ",
        "service": "REPAIR", "technician": "Alex R.", "lead_source": "Website",
        "status": "completed", "revenue": "$1,250.50", "cost": "400"}


def test_clean_job_normalizes_text_and_money():
    c = clean_job(GOOD)
    assert c["job_id"] == "J1" and c["customer_type"] == "residential"
    assert c["service"] == "repair" and str(c["revenue"]) == "1250.50"


def test_rejects_bad_values():
    import pytest
    for bad, msg in [({"job_date": "2026-13-45"}, "valid"), ({"revenue": "-5"}, "negative"),
                     ({"service": "x"}, "not one of"), ({"job_id": ""}, "missing"),
                     ({"job_date": "2999-01-01"}, "future"),
                     ({"status": "cancelled"}, "cancelled")]:
        with pytest.raises(RowError, match=msg):
            clean_job({**GOOD, **bad})


def test_generated_data_imports_and_bad_rows_are_logged(db, tmp_path):
    info = generate(tmp_path, end=date(2026, 6, 30), days=60)
    run = import_csv(db, tmp_path / "jobs.csv", "jobs")
    assert run.status == "ok"
    assert run.rows_loaded == info["jobs"]
    assert run.rows_rejected == 4 and run.rows_duplicate == 1
    assert db.scalar(select(func.count()).select_from(RejectedRow)) == 4
    exp = import_csv(db, tmp_path / "expenses.csv", "expenses")
    assert exp.rows_loaded == info["expenses"] == db.scalar(select(func.count()).select_from(Expense))


def test_reimport_is_safe(db, tmp_path):
    generate(tmp_path, end=date(2026, 6, 30), days=30)
    first = import_csv(db, tmp_path / "jobs.csv", "jobs")
    second = import_csv(db, tmp_path / "jobs.csv", "jobs")
    assert second.rows_loaded == 0
    assert second.rows_duplicate == first.rows_loaded + 1
    assert db.scalar(select(func.count()).select_from(Job)) == first.rows_loaded


def test_missing_file_marks_run_failed(db, tmp_path):
    run = import_csv(db, tmp_path / "nope.csv", "jobs")
    assert run.status == "failed" and "FileNotFoundError" in run.error


def test_generator_is_reproducible(tmp_path):
    a = generate(tmp_path / "a", end=date(2026, 6, 30), days=30)
    b = generate(tmp_path / "b", end=date(2026, 6, 30), days=30)
    assert a == b
    assert (tmp_path / "a/jobs.csv").read_text() == (tmp_path / "b/jobs.csv").read_text()
