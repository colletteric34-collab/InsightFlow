"""Turn the numbers into a short plain-English explanation.

Safety rules, because AI models can make up numbers:
  1. The AI only gets the facts we computed (JSON), never raw data access.
  2. After it answers, we check EVERY number in its text against those facts.
     If it mentions a number we did not give it, we throw the answer away
     and use the template explanation instead ("number guard").
  3. If the AI is off, slow or broken, the template is used. Reports never fail.
"""
import json
import logging
import re

import httpx

from insightflow.config import settings
from insightflow.logging_setup import log_event

log = logging.getLogger(__name__)

NICE = {
    "revenue": "revenue", "jobs_completed": "completed jobs", "avg_ticket": "average ticket",
    "gross_margin_pct": "gross margin %", "repair_jobs": "repair jobs",
    "maintenance_jobs": "maintenance visits", "install_jobs": "install jobs",
    "install_revenue": "install revenue", "jobs_cancelled": "cancelled jobs",
}
SYSTEM = (
    "You are a business analyst for {company}, an HVAC company (the data is simulated). "
    "Write 3-5 short sentences for the owner: what changed this week, why it matters, and "
    "one practical next step. Use ONLY numbers that appear in the JSON you are given, "
    "written the same way. Do not invent causes as facts; say 'may' or 'could'. Plain text, no lists."
)


def _facts(summary: dict) -> dict:
    t = summary["this_week"]
    return {
        "week": f"{t['week_start']} to {t['week_end']}",
        "revenue": t["revenue"], "jobs_completed": t["jobs_completed"],
        "avg_ticket": t["avg_ticket"], "profit": t["profit"],
        "week_over_week_pct": summary["week_over_week_pct"],
        "unusual_changes": [
            {"metric": NICE.get(a["metric"], a["metric"]), "this_week": a["value"],
             "normal_average": a["normal_avg"], "change_pct": a["change_pct"],
             "good_or_bad": a["good_or_bad"]}
            for a in summary["anomalies"]
        ],
    }


def template(summary: dict) -> str:
    t = summary["this_week"]
    parts = [f"Week {t['week_start']} to {t['week_end']}: revenue ${t['revenue']:,.2f} from "
             f"{t['jobs_completed']} completed jobs (average ticket ${t['avg_ticket']:,.2f})."]
    bad = [a for a in summary["anomalies"] if a["good_or_bad"] == "bad"]
    good = [a for a in summary["anomalies"] if a["good_or_bad"] == "good"]
    for a in bad[:3]:
        parts.append(f"Warning: {NICE.get(a['metric'], a['metric'])} is {a['value']:g}, "
                     f"{abs(a['change_pct']):g}% {a['direction']} from the normal {a['normal_avg']:g}.")
    for a in good[:2]:
        parts.append(f"Good news: {NICE.get(a['metric'], a['metric'])} is "
                     f"{abs(a['change_pct']):g}% {a['direction']} from normal.")
    if not summary["anomalies"]:
        parts.append("Nothing unusual compared with the previous 8 weeks.")
    elif bad:
        parts.append("Next step: look into the warning above before it affects next week.")
    return " ".join(parts)


_NUM = re.compile(r"-?\d[\d,]*\.?\d*")


def _allowed_numbers(obj) -> set[float]:
    out: set[float] = set()

    def walk(v):
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            for x in (v, abs(v)):
                out.update({round(x, 2), round(x, 1), round(x), round(x, 2) // 1})
        elif isinstance(v, str):
            for m in _NUM.findall(v):
                walk(float(m.replace(",", "")))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(obj)
    return out | {1, 2, 3, 4, 5, 6, 7, 8, 10, 12}  # small counting words ("8 weeks")


def numbers_ok(text: str, facts: dict) -> tuple[bool, list[str]]:
    allowed = _allowed_numbers(facts)
    bad = []
    for m in _NUM.findall(text):
        raw = m.rstrip(".,")
        try:
            v = abs(float(raw.replace(",", "")))
        except ValueError:
            continue
        if not any(abs(v - a) < 0.011 or abs(round(v) - a) < 0.5 and v == round(v) and abs(v - a) < 0.5
                   for a in allowed):
            bad.append(raw)
    return (not bad, bad)


def explain(summary: dict, client: httpx.Client | None = None) -> dict:
    if "error" in summary:
        return {"text": "No data imported yet.", "engine": "template"}
    fallback = {"text": template(summary), "engine": "template"}
    if settings.ai_provider != "lmstudio":
        return fallback
    facts = _facts(summary)
    payload = {"model": settings.local_model, "temperature": 0.2, "max_tokens": 400,
               "messages": [{"role": "system", "content": SYSTEM.format(company=settings.company_name)},
                            {"role": "user", "content": json.dumps(facts)}]}
    own = client is None
    client = client or httpx.Client(timeout=90)
    try:
        r = client.post(f"{settings.lmstudio_url}/v1/chat/completions", json=payload)
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"].strip()
        ok, bad = numbers_ok(text, facts)
        if not ok:
            log_event(log, "AI answer rejected by number guard", unknown_numbers=bad[:10])
            return {**fallback, "rejected_ai_reason": f"unverified numbers: {bad[:5]}"}
        return {"text": text, "engine": f"local:{settings.local_model}"}
    except Exception as e:
        log_event(log, "AI explanation failed, using template", error=f"{type(e).__name__}: {e}")
        return fallback
    finally:
        if own:
            client.close()
