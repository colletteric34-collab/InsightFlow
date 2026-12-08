"""Business analysis: weekly numbers, trends, and unusual changes.

Anomaly rule (plain statistics, no AI):
  For each metric we compare the LAST 7 DAYS with the 8 weeks before it.
  z = (this week - average of those 8 weeks) / their standard deviation.
  |z| >= 2 means "outside the normal range" (roughly the most unusual 5%).
  We also require at least a 20% change so tiny wobbles are ignored.
Every number comes straight from the database; nothing is estimated.
"""
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, pstdev

from sqlalchemy import select
from sqlalchemy.orm import Session

from insightflow.models import Expense, Job

Z_LIMIT = 2.0
MIN_CHANGE = 0.20
BASELINE_WEEKS = 8


def _window_metrics(jobs: list[Job], expenses: list[Expense]) -> dict:
    done = [j for j in jobs if j.status == "completed"]
    revenue = sum(float(j.revenue) for j in done)
    job_cost = sum(float(j.cost) for j in done)
    overhead = sum(float(e.amount) for e in expenses)
    m = {
        "revenue": round(revenue, 2),
        "jobs_completed": len(done),
        "jobs_cancelled": len(jobs) - len(done),
        "avg_ticket": round(revenue / len(done), 2) if done else 0.0,
        "gross_margin_pct": round(100 * (revenue - job_cost) / revenue, 1) if revenue else 0.0,
        "overhead": round(overhead, 2),
        "profit": round(revenue - job_cost - overhead, 2),
    }
    for service in ("repair", "maintenance", "install"):
        s = [j for j in done if j.service == service]
        m[f"{service}_jobs"] = len(s)
        m[f"{service}_revenue"] = round(sum(float(j.revenue) for j in s), 2)
    return m


def _load(db: Session, start: date, end: date):
    jobs = db.scalars(select(Job).where(Job.job_date >= start, Job.job_date <= end)).all()
    exps = db.scalars(select(Expense).where(Expense.expense_date >= start,
                                            Expense.expense_date <= end)).all()
    return jobs, exps


def latest_date(db: Session) -> date | None:
    return db.scalar(select(Job.job_date).order_by(Job.job_date.desc()).limit(1))


def weekly(db: Session, weeks: int = 12, end: date | None = None) -> list[dict]:
    """Metrics for each of the last N 7-day windows, oldest first."""
    end = end or latest_date(db)
    if end is None:
        return []
    start = end - timedelta(days=7 * weeks - 1)
    jobs, exps = _load(db, start, end)
    jb, eb = defaultdict(list), defaultdict(list)
    for j in jobs:
        jb[(end - j.job_date).days // 7].append(j)
    for e in exps:
        eb[(end - e.expense_date).days // 7].append(e)
    out = []
    for k in range(weeks - 1, -1, -1):
        w_end = end - timedelta(days=7 * k)
        out.append({"week_start": (w_end - timedelta(days=6)).isoformat(),
                    "week_end": w_end.isoformat(), **_window_metrics(jb[k], eb[k])})
    return out


# Metrics where going DOWN is bad (cancellations are the reverse).
WATCH = ["revenue", "jobs_completed", "avg_ticket", "gross_margin_pct",
         "repair_jobs", "maintenance_jobs", "install_jobs", "install_revenue", "jobs_cancelled"]


def anomalies(db: Session, end: date | None = None) -> list[dict]:
    weeks = weekly(db, BASELINE_WEEKS + 1, end)
    if len(weeks) < BASELINE_WEEKS + 1:
        return []
    current, base = weeks[-1], weeks[:-1]
    found = []
    for metric in WATCH:
        hist = [w[metric] for w in base]
        avg, sd = mean(hist), pstdev(hist)
        value = current[metric]
        if avg == 0:
            continue
        change = (value - avg) / avg
        z = (value - avg) / sd if sd else 0.0
        if abs(z) >= Z_LIMIT and abs(change) >= MIN_CHANGE:
            bad = (change < 0) != (metric == "jobs_cancelled")
            found.append({
                "metric": metric, "value": value, "normal_avg": round(avg, 2),
                "normal_low": round(avg - Z_LIMIT * sd, 2), "normal_high": round(avg + Z_LIMIT * sd, 2),
                "change_pct": round(100 * change, 1), "z_score": round(z, 2),
                "direction": "down" if change < 0 else "up",
                "severity": "high" if abs(z) >= 3 else "medium",
                "good_or_bad": "bad" if bad else "good",
                "week": f"{current['week_start']} to {current['week_end']}",
            })
    return sorted(found, key=lambda a: -abs(a["z_score"]))


def summary(db: Session, end: date | None = None) -> dict:
    w = weekly(db, 5, end)
    if not w:
        return {"error": "no data imported yet"}
    this, last = w[-1], w[-2]
    month = weekly(db, 4, end)
    return {
        "as_of": w[-1]["week_end"],
        "this_week": this,
        "last_week": last,
        "week_over_week_pct": {k: (round(100 * (this[k] - last[k]) / last[k], 1) if last[k] else None)
                               for k in ("revenue", "jobs_completed", "avg_ticket", "profit")},
        "last_4_weeks_revenue": round(sum(x["revenue"] for x in month), 2),
        "anomalies": anomalies(db, end),
        "data_note": "All figures come from SIMULATED data for a fictional company.",
    }
