from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from insightflow import db as dbmod, explain, leadflow
from insightflow.analysis import summary
from insightflow.config import settings
from insightflow.generate import generate
from insightflow.ingest import import_csv

END = date(2026, 6, 30)


@pytest.fixture
def loaded(db, tmp_path):
    generate(tmp_path, end=END, days=120, bad_rows=0)
    import_csv(db, tmp_path / "jobs.csv", "jobs")
    import_csv(db, tmp_path / "expenses.csv", "expenses")
    return db


def _fake_ai(reply):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_template_mentions_bad_anomaly(loaded):
    t = explain.template(summary(loaded, END))
    assert "install jobs" in t and "Warning" in t


def test_ai_text_with_real_numbers_is_kept(loaded, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "lmstudio")
    s = summary(loaded, END)
    rev = s["this_week"]["revenue"]
    out = explain.explain(s, _fake_ai(f"Revenue was ${rev:,.2f} over the last 7 days."))
    assert out["engine"].startswith("local:")


def test_number_guard_rejects_invented_numbers(loaded, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "lmstudio")
    out = explain.explain(summary(loaded, END), _fake_ai("Revenue jumped to $987,654.32!"))
    assert out["engine"] == "template" and "987" in out["rejected_ai_reason"]


def test_ai_down_falls_back(loaded, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "lmstudio")
    def boom(request):
        raise httpx.ConnectError("refused")
    out = explain.explain(summary(loaded, END), httpx.Client(transport=httpx.MockTransport(boom)))
    assert out["engine"] == "template"


def test_leadflow_down_is_reported_not_crashing():
    def boom(request):
        raise httpx.ConnectError("refused")
    r = leadflow.lead_summary(client=httpx.Client(transport=httpx.MockTransport(boom)))
    assert r["available"] is False


def test_api_endpoints(loaded, monkeypatch):
    from insightflow import main
    monkeypatch.setattr(leadflow, "lead_summary", lambda days=7: {"available": False})
    main.app.dependency_overrides[main.get_db] = lambda: loaded
    c = TestClient(main.app)
    assert c.get("/health").json() == {"status": "ok"}
    assert len(c.get("/metrics/weekly?weeks=4").json()) == 4
    assert any(a["metric"] == "install_jobs" for a in c.get("/anomalies").json())
    txt = c.get("/report.txt?ai=false").text
    assert "InsightFlow weekly report" in txt and "Simulated" in txt
    assert c.post("/imports?folder=/etc").status_code == 400
    main.app.dependency_overrides.clear()


def test_alerts_endpoint(loaded, monkeypatch):
    from insightflow import main
    main.app.dependency_overrides[main.get_db] = lambda: loaded
    a = TestClient(main.app).get("/alerts").json()
    main.app.dependency_overrides.clear()
    assert a["count"] >= 1 and "install jobs" in a["text"]


def test_n8n_workflows_are_valid_json():
    import json, pathlib
    for f in pathlib.Path("n8n").glob("*.json"):
        wf = json.loads(f.read_text())
        names = {n["name"] for n in wf["nodes"]}
        for src, out in wf["connections"].items():
            assert src in names
            for branch in out["main"]:
                for link in branch:
                    assert link["node"] in names
