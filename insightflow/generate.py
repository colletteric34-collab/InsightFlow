"""Generate SIMULATED business data for a fake HVAC company.

Nothing here is real. The numbers follow simple, documented rules so the
analysis has realistic patterns to find:
  * Seasonality: more jobs in summer (AC) and winter (heating).
  * Weekends are slower.
  * Scenario (on purpose, for the demo): in the last 14 days, install jobs
    drop sharply, as if a key installer were out. The anomaly detector
    should catch this. Turn it off with inject_dip=False.
  * A few deliberately broken rows (bad_rows=N) test the validator.
The same seed always produces the same files (reproducible).
"""
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

TECHS = ["Alex R.", "Jordan M.", "Sam T.", "Casey L."]
SOURCES = ["website", "google_ads", "referral", "repeat", "leadflow"]
SERVICES = {  # service: (weight, revenue range, cost share range)
    "repair": (0.55, (150, 900), (0.35, 0.55)),
    "maintenance": (0.30, (89, 249), (0.25, 0.40)),
    "install": (0.15, (4500, 12000), (0.55, 0.70)),
}
EXPENSES = {  # category: (frequency in days, amount range)
    "rent": (30, (3200, 3200)),
    "fuel": (7, (380, 620)),
    "advertising": (14, (700, 1500)),
    "software": (30, (240, 240)),
    "insurance": (30, (1100, 1100)),
}
JOB_FIELDS = ["job_id", "job_date", "customer_type", "service", "technician",
              "lead_source", "status", "revenue", "cost"]
EXPENSE_FIELDS = ["expense_id", "expense_date", "category", "amount"]


def _season(d: date) -> float:
    # Two peaks: mid-July and mid-January. Range about 0.7x to 1.3x.
    return 1.0 + 0.3 * math.cos(4 * math.pi * (d.timetuple().tm_yday - 196) / 365)


def generate(out_dir: Path, end: date | None = None, days: int = 365, seed: int = 42,
             inject_dip: bool = True, bad_rows: int = 5) -> dict:
    rng = random.Random(seed)
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs, expenses = [], []
    n = 0
    for i in range(days):
        d = start + timedelta(days=i)
        base = 9 * _season(d) * (0.55 if d.weekday() >= 5 else 1.0)
        for _ in range(max(0, round(rng.gauss(base, 2)))):
            service = rng.choices(list(SERVICES), [s[0] for s in SERVICES.values()])[0]
            if inject_dip and service == "install" and (end - d).days < 14 and rng.random() < 0.8:
                continue  # scenario: installs mostly stop in the last 2 weeks
            _, (lo, hi), (clo, chi) = SERVICES[service]
            cancelled = rng.random() < 0.06
            revenue = 0.0 if cancelled else round(rng.uniform(lo, hi), 2)
            n += 1
            jobs.append({
                "job_id": f"J{n:06d}", "job_date": d.isoformat(),
                "customer_type": "commercial" if rng.random() < 0.2 else "residential",
                "service": service, "technician": rng.choice(TECHS),
                "lead_source": rng.choice(SOURCES),
                "status": "cancelled" if cancelled else "completed",
                "revenue": f"{revenue:.2f}",
                "cost": f"{round(revenue * rng.uniform(clo, chi), 2):.2f}",
            })
        for cat, (every, (lo, hi)) in EXPENSES.items():
            if i % every == 0:
                expenses.append({"expense_id": f"E{len(expenses) + 1:05d}",
                                 "expense_date": d.isoformat(), "category": cat,
                                 "amount": f"{rng.uniform(lo, hi):.2f}"})
    # Deliberately broken rows so the validator has something to reject.
    broken = [
        {**jobs[0], "job_id": "", },                                  # missing id
        {**jobs[1], "job_id": "BAD1", "job_date": "2026-13-45"},       # impossible date
        {**jobs[2], "job_id": "BAD2", "revenue": "-50.00"},            # negative money
        {**jobs[3], "job_id": "BAD3", "service": "teleportation"},     # unknown service
        jobs[4],                                                       # exact duplicate
    ][:bad_rows]
    _write(out_dir / "jobs.csv", JOB_FIELDS, jobs + broken)
    _write(out_dir / "expenses.csv", EXPENSE_FIELDS, expenses)
    return {"jobs": len(jobs), "expenses": len(expenses), "bad_rows": len(broken),
            "start": start.isoformat(), "end": end.isoformat()}


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
