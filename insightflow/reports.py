"""Assemble the full report (numbers + explanation + leads) and a text version."""
from sqlalchemy.orm import Session

from insightflow import analysis, explain, leadflow


def build(db: Session, with_ai: bool = True) -> dict:
    s = analysis.summary(db)
    if "error" in s:
        return s
    exp = explain.explain(s) if with_ai else {"text": explain.template(s), "engine": "template"}
    return {**s, "explanation": exp, "leads": leadflow.lead_summary()}


def as_text(r: dict) -> str:
    if "error" in r:
        return f"InsightFlow: {r['error']}"
    t, w = r["this_week"], r["week_over_week_pct"]

    def pct(v):
        return "n/a" if v is None else f"{v:+.1f}%"
    lines = [
        f"📊 InsightFlow weekly report ({t['week_start']} to {t['week_end']})",
        f"Revenue: ${t['revenue']:,.2f} ({pct(w['revenue'])} vs last week)",
        f"Jobs completed: {t['jobs_completed']} ({pct(w['jobs_completed'])})",
        f"Average ticket: ${t['avg_ticket']:,.2f} | Profit: ${t['profit']:,.2f}",
    ]
    bad = [a for a in r["anomalies"] if a["good_or_bad"] == "bad"]
    if bad:
        lines.append("⚠️ Needs attention: " + "; ".join(
            f"{explain.NICE.get(a['metric'], a['metric'])} {a['change_pct']:+g}%" for a in bad))
    lead = r.get("leads", {})
    if lead.get("available"):
        lines.append(f"Leads (LeadFlow): {lead['total_leads']} new, avg score {lead['avg_score']}")
    lines += ["", r["explanation"]["text"], "", "(Simulated data for a fictional company.)"]
    return "\n".join(lines)
