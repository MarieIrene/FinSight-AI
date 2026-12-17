"""Assessment History: every saved assessment, from the database."""

import pandas as pd
import streamlit as st

from app.client import ApiError
from app.dashboard import ui

ui.setup_page("Assessment History", "All saved assessments")
api = ui.get_api()


@st.dialog("Assessment report", width="large")
def show_report(item: dict) -> None:
    """Re-runs the model on the saved ratios (without saving) to show the full report."""
    try:
        report = api.assess(item["ratios"], save=False)
    except ApiError as e:
        ui.show_error(e)
        return
    st.caption(f"Saved {ui.fmt_date(item['created_at'])} · assessment #{item['id']} · model {item['model_version']}")
    ui.render_report(report, item)
    if st.button("Open in simulator", icon=":material/tune:"):
        st.session_state["sim_base"] = {"ratios": item["ratios"], "meta": item}
        st.switch_page("app/dashboard/views/simulator.py")


@st.dialog("Delete every saved assessment?")
def confirm_clear() -> None:
    st.write("This removes all assessments from the database. It cannot be undone.")
    c1, c2 = st.columns(2)
    if c1.button("Delete all", type="primary", use_container_width=True):
        try:
            deleted = api.clear_assessments()["deleted"]
            st.toast(f"{deleted} assessments deleted", icon=":material/delete:")
        except ApiError as e:
            ui.show_error(e)
        st.rerun()
    if c2.button("Cancel", use_container_width=True):
        st.rerun()


ui.page_head("Assessment history", "Every saved assessment. Open one to see its full report and recommendations.")

with st.container(key="card"):
    c1, c2, c3, c4 = st.columns([3, 1.4, 1, 1], vertical_alignment="bottom")
    search = c1.text_input("Search", placeholder="Search by business or sector…", label_visibility="collapsed")
    level = c2.selectbox("Risk level", ["All risk levels", *ui.LEVELS], label_visibility="collapsed",
                         format_func=lambda v: v if v == "All risk levels" else ui.LEVEL_TEXT[v])
    try:
        data = api.assessments(limit=500, search=search.strip() or None,
                               risk_level=None if level == "All risk levels" else level)
    except ApiError as e:
        ui.show_error(e)
        st.stop()
    items = data["items"]
    export = pd.DataFrame([{"id": i["id"], "created_at": i["created_at"], "business_name": i["business_name"],
                            "sector": i["sector"], "period": i["period"], "risk_level": i["risk_level"],
                            "risk_score": i["risk_score"], "health_score": i["health_score"], **i["ratios"],
                            "warning_signs": "; ".join(i["warning_signs"])} for i in items])
    c3.download_button("Export CSV", export.to_csv(index=False), "finsight_history.csv", "text/csv",
                       icon=":material/download:", use_container_width=True, disabled=not items)
    if c4.button("Clear all", icon=":material/delete:", use_container_width=True, disabled=not items):
        confirm_clear()

    if not items:
        ui.render(ui.empty_state("No assessments found", "Try another filter or run a new assessment.", "info"))
        st.stop()

    body = [f"""
      <tr style="animation-delay:{min(n, 20) * 25}ms">
        <td class="tabular muted">#{i['id']}</td>
        <td><strong>{ui.esc(i['business_name'] or 'Unnamed business')}</strong></td>
        <td>{ui.esc(i['sector'] or '–')}</td><td>{ui.esc(i['period'] or '–')}</td>
        <td class="muted">{ui.esc(ui.fmt_date(i['created_at']))}</td>
        <td>{ui.badge(i['risk_level'])}</td><td>{ui.score_bar(i['health_score'], i['risk_level'])}</td>
        <td class="num tabular">{i['ratios']['debt_ratio']:.3f}</td>
        <td class="num tabular">{i['ratios']['net_income_to_assets']:.3f}</td>
        <td class="muted">{ui.esc(i['source'])}</td>
      </tr>""" for n, i in enumerate(items)]
    ui.render(ui.table([("#", ""), ("Business", ""), ("Sector", ""), ("Period", ""), ("Date", ""), ("Risk level", ""),
                      ("Health score", ""), ("Debt ratio", "num"), ("Net income / assets", "num"), ("Source", "")], body)
            + f'<p class="table-foot">{data["total"]} assessment{"s" if data["total"] != 1 else ""}</p>')

    by_id = {i["id"]: i for i in items}
    s1, s2, s3 = st.columns([3, 1, 1], vertical_alignment="bottom")
    chosen = s1.selectbox("Open an assessment", list(by_id),
                          format_func=lambda k: f"#{k} · {by_id[k]['business_name'] or 'Unnamed business'} · "
                                                f"{ui.LEVEL_TEXT[by_id[k]['risk_level']]}")
    if s2.button("View report", type="primary", icon=":material/visibility:", use_container_width=True):
        show_report(by_id[chosen])
    if s3.button("Delete", icon=":material/delete:", use_container_width=True):
        try:
            api.delete_assessment(chosen)
            st.toast(f"Assessment #{chosen} deleted", icon=":material/delete:")
            st.rerun()
        except ApiError as e:
            ui.show_error(e)
