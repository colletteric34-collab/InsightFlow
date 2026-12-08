from datetime import date

from insightflow.analysis import anomalies, summary, weekly
from insightflow.generate import generate
from insightflow.ingest import import_csv

END = date(2026, 6, 30)


def _load(db, tmp_path, dip):
    generate(tmp_path, end=END, days=120, inject_dip=dip, bad_rows=0)
    import_csv(db, tmp_path / "jobs.csv", "jobs")
    import_csv(db, tmp_path / "expenses.csv", "expenses")


def test_weekly_windows_are_7_days_and_ordered(db, tmp_path):
    _load(db, tmp_path, False)
    w = weekly(db, 4, END)
    assert len(w) == 4 and w[-1]["week_end"] == "2026-06-30"
    assert w[0]["week_start"] < w[-1]["week_start"]
    assert all(x["revenue"] >= 0 and 0 <= x["gross_margin_pct"] <= 100 for x in w)


def test_injected_install_slump_is_detected(db, tmp_path):
    _load(db, tmp_path, True)
    found = {a["metric"]: a for a in anomalies(db, END)}
    assert "install_jobs" in found
    a = found["install_jobs"]
    assert a["direction"] == "down" and a["good_or_bad"] == "bad" and a["change_pct"] <= -20


def test_no_install_alert_without_the_slump(db, tmp_path):
    _load(db, tmp_path, False)
    bad = {a["metric"] for a in anomalies(db, END) if a["good_or_bad"] == "bad"}
    assert "install_jobs" not in bad


def test_summary_on_empty_db(db):
    assert summary(db) == {"error": "no data imported yet"}


def test_summary_has_week_over_week(db, tmp_path):
    _load(db, tmp_path, True)
    s = summary(db, END)
    assert s["as_of"] == "2026-06-30" and "revenue" in s["week_over_week_pct"]
    assert "SIMULATED" in s["data_note"]
