"""InsightFlow dashboard. Run: streamlit run dashboard/app.py
Reads only from the InsightFlow API, so the API is the single source of truth."""
import os

import httpx
import pandas as pd
import streamlit as st

API = os.getenv("INSIGHTFLOW_API", "http://localhost:8020")
st.set_page_config(page_title="InsightFlow", page_icon="📊", layout="wide")
st.title("📊 InsightFlow — Great Lakes Comfort HVAC")
st.caption("All figures come from SIMULATED data for a fictional company.")


@st.cache_data(ttl=60)
def get(path):
    r = httpx.get(f"{API}{path}", timeout=120)
    r.raise_for_status()
    return r.json()


try:
    weeks = st.sidebar.slider("Weeks to show", 4, 52, 12)
    use_ai = st.sidebar.checkbox("AI explanation (local model)", value=True)
    report = get(f"/report?ai={str(use_ai).lower()}")
    weekly = pd.DataFrame(get(f"/metrics/weekly?weeks={weeks}"))
except Exception as e:
    st.error(f"Cannot reach the InsightFlow API at {API}. Is it running? ({e})")
    st.stop()

if "error" in report:
    st.warning(report["error"])
    st.stop()

t, w = report["this_week"], report["week_over_week_pct"]
st.subheader(f"Week {t['week_start']} to {t['week_end']}")
c = st.columns(4)
c[0].metric("Revenue", f"${t['revenue']:,.0f}", f"{w['revenue']}%" if w["revenue"] is not None else None)
c[1].metric("Jobs completed", t["jobs_completed"], f"{w['jobs_completed']}%" if w["jobs_completed"] is not None else None)
c[2].metric("Average ticket", f"${t['avg_ticket']:,.0f}", f"{w['avg_ticket']}%" if w["avg_ticket"] is not None else None)
c[3].metric("Profit", f"${t['profit']:,.0f}", f"{w['profit']}%" if w["profit"] is not None else None)

st.info(f"**What this means** ({report['explanation']['engine']}): {report['explanation']['text']}")

bad = [a for a in report["anomalies"] if a["good_or_bad"] == "bad"]
good = [a for a in report["anomalies"] if a["good_or_bad"] == "good"]
for a in bad:
    st.error(f"⚠️ {a['metric'].replace('_', ' ')}: {a['value']:g} — {a['change_pct']:+g}% vs normal "
             f"{a['normal_avg']:g} (normal range {a['normal_low']:g}–{a['normal_high']:g})")
for a in good:
    st.success(f"✅ {a['metric'].replace('_', ' ')}: {a['change_pct']:+g}% vs normal")

weekly = weekly.set_index("week_end")
left, right = st.columns(2)
left.markdown("**Revenue and profit by week**")
left.line_chart(weekly[["revenue", "profit"]])
right.markdown("**Completed jobs by type**")
right.bar_chart(weekly[["repair_jobs", "maintenance_jobs", "install_jobs"]])

lead = report.get("leads", {})
st.markdown("**Leads (from LeadFlow)**")
if lead.get("available"):
    st.write(f"{lead['total_leads']} new leads in the last {lead['period_days']} days, "
             f"average AI score {lead['avg_score']}. By priority: {lead['by_priority']}")
else:
    st.caption("LeadFlow is not running, so lead numbers are not shown.")

with st.expander("Data quality: recent imports"):
    st.dataframe(pd.DataFrame(get("/imports")), use_container_width=True)
