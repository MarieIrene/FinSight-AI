"""Dashboard: overview of every saved assessment."""

from datetime import date

import streamlit as st

from app.client import ApiError
from app.dashboard import ui

ui.setup_page("Dashboard", "Overview of all business assessments")
api = ui.get_api()

head, action = st.columns([4, 1], vertical_alignment="bottom")
with head:
    ui.page_head("Financial health overview",
                 "Monitor the risk level of every business you have assessed and catch warning signs before they become failures.")
with action:
    if st.button("New assessment", type="primary", icon=":material/add:", use_container_width=True):
        st.switch_page("app/dashboard/views/assess.py")

try:
    stats = api.stats()
    info = ui.model_info()
except ApiError as e:
    ui.show_error(e)
    st.stop()

total = stats["total_assessments"]
high = stats["by_level"]["High"]
cv = info["metrics"]["cross_validation"]
ui.render('<div class="grid grid-4 stagger">'
        + ui.kpi("Businesses assessed", f"{total:,}", "All saved assessments", "building", "navy")
        + ui.kpi("Average health score", ui.num(stats["average_health_score"], 1), "100 = no warning signal", "heart")
        + ui.kpi("High-risk businesses", f"{high:,}", f"{high / total:.0%} of all assessed" if total else "Need immediate action",
                 "High", icon_style="background:var(--high-bg);color:var(--high)")
        + ui.kpi("Model ROC AUC", f"{cv['roc_auc']['mean']:.3f}", "Cross-validated · 1.0 = perfect ranking", "target")
        + "</div>")

trend_points = [
    {"label": date.fromisoformat(t["date"]).strftime("%d %b"), "value": t["average_health_score"],
     "extra": f"{t['count']} assessment{'s' if t['count'] != 1 else ''}"}
    for t in stats["trend"] if t["average_health_score"] is not None
]
left, right = st.columns([1.55, 1])
with left:
    ui.render(ui.card("Average health score over time", ui.line_chart(trend_points), hint="Daily average · last 14 active days"))
with right:
    ui.render(ui.card("Risk distribution", ui.donut(stats["by_level"]), hint=f"{total} total"))

recent = stats["recent"]
if recent:
    items = "".join(f"""
      <div class="recent-item">
        <div class="avatar">{ui.esc(ui.initials(r['business_name']))}</div>
        <div class="ri-main"><div class="ri-name">{ui.esc(r['business_name'] or 'Unnamed business')}</div>
          <div class="ri-sub">{ui.esc(r['sector'] or 'No sector')} · {ui.esc(ui.fmt_date(r['created_at']))}</div></div>
        <span class="tabular muted" style="font-size:13px" title="Health score">{ui.num(r['health_score'], 1)}</span>
        {ui.badge(r['risk_level'])}
      </div>""" for r in recent)
    recent_html = f'<div class="recent-list">{items}</div>'
else:
    recent_html = '<div class="empty-state" style="padding:30px"><p>No assessments yet. Assess your first business to see it here.</p></div>'

sector_rows = [
    {"label": s["sector"], "value": s["average_health_score"] or 0, "display": f"{s['count']}",
     "tip": f"{s['sector']}: {s['count']} assessed · average health score {ui.num(s['average_health_score'], 1)}"}
    for s in stats["sectors"]
]
left, right = st.columns([1.55, 1])
with left:
    ui.render(ui.card("Recent assessments", recent_html, hint="Newest first"))
    if recent and st.button("View all assessments", icon=":material/history:"):
        st.switch_page("app/dashboard/views/history.py")
with right:
    ui.render(ui.card("Assessments by sector", ui.hbars(sector_rows, max_value=100), hint="Count · bar = average health score"))
