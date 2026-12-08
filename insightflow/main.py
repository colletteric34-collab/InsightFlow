"""InsightFlow API. Docs at http://localhost:8020/docs"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from insightflow import analysis, db as dbmod, reports
from insightflow.config import settings
from insightflow.ingest import import_csv
from insightflow.logging_setup import setup_logging
from insightflow.models import ImportRun, RejectedRow

setup_logging(settings.log_level)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app):
    dbmod.Base.metadata.create_all(dbmod.engine)
    yield


app = FastAPI(title="InsightFlow", version="0.3.0", lifespan=lifespan,
              description="AI business-intelligence agent for a SIMULATED HVAC company")


def get_db():
    yield from dbmod.get_session()


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    return {"status": "ok"}


@app.post("/imports")
def run_import(folder: str = "data/raw", db: Session = Depends(get_db)):
    base = Path(folder).resolve()
    if not base.is_relative_to(Path("data").resolve()):
        raise HTTPException(400, "folder must be inside the data/ directory")
    out = {}
    for kind in ("jobs", "expenses"):
        r = import_csv(db, base / f"{kind}.csv", kind)
        out[kind] = {"status": r.status, "loaded": r.rows_loaded, "duplicate": r.rows_duplicate,
                     "rejected": r.rows_rejected, "error": r.error}
    out["failed"] = sum(1 for k in ("jobs", "expenses") if out[k]["status"] == "failed")
    return out


@app.get("/imports")
def list_imports(limit: int = Query(10, le=100), db: Session = Depends(get_db)):
    runs = db.scalars(select(ImportRun).order_by(ImportRun.id.desc()).limit(limit)).all()
    return [{"id": r.id, "kind": r.kind, "source": r.source, "status": r.status,
             "read": r.rows_read, "loaded": r.rows_loaded, "duplicate": r.rows_duplicate,
             "rejected": r.rows_rejected, "error": r.error, "started_at": r.started_at} for r in runs]


@app.get("/imports/{run_id}/rejected")
def rejected(run_id: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(RejectedRow).where(RejectedRow.import_run_id == run_id)).all()
    return [{"line": r.line_number, "reason": r.reason, "raw": r.raw} for r in rows]


@app.get("/metrics/weekly")
def weekly(weeks: int = Query(12, ge=1, le=104), db: Session = Depends(get_db)):
    return analysis.weekly(db, weeks)


@app.get("/anomalies")
def anomalies(db: Session = Depends(get_db)):
    return analysis.anomalies(db)


@app.get("/report")
def report(ai: bool = True, db: Session = Depends(get_db)):
    return reports.build(db, with_ai=ai)


@app.get("/report.txt", response_class=PlainTextResponse)
def report_txt(ai: bool = True, db: Session = Depends(get_db)):
    return reports.as_text(reports.build(db, with_ai=ai))


@app.get("/alerts")
def alerts(db: Session = Depends(get_db)):
    """What n8n checks: problems worth a Telegram message right now."""
    from datetime import datetime, timedelta
    bad = [a for a in analysis.anomalies(db) if a["good_or_bad"] == "bad"]
    since = datetime.now() - timedelta(days=1)
    failed = db.scalars(select(ImportRun).where(ImportRun.status == "failed",
                                                ImportRun.started_at >= since)).all()
    lines = [f"- {a['metric'].replace('_', ' ')}: {a['value']:g} ({a['change_pct']:+g}% vs normal "
             f"{a['normal_avg']:g}, {a['severity']})" for a in bad]
    lines += [f"- import of {r.kind} failed: {r.error}" for r in failed]
    return {"count": len(lines),
            "text": ("🚨 InsightFlow alerts\n" + "\n".join(lines)) if lines else "",
            "anomalies": bad, "failed_imports": len(failed)}
