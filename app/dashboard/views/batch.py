"""Batch Analysis: screen many businesses from a CSV file."""

import pandas as pd
import streamlit as st

from app.client import ApiError
from app.dashboard import ui

ui.setup_page("Batch Analysis", "Screen many businesses from a CSV file")
api = ui.get_api()
refs = ui.inputs_by_key()

head, action = st.columns([4, 1], vertical_alignment="bottom")
with head:
    ui.page_head("Batch analysis",
                 "Upload a CSV file with many businesses to screen them all at once. Required columns: "
                 f"<code>{', '.join(refs)}</code> (optional: <code>business_name, sector, period</code>).")
with action:
    st.download_button("Download template", api.template_csv(), "finsight_template.csv", "text/csv",
                       icon=":material/download:", use_container_width=True)

with st.container(key="card"):
    upload = st.file_uploader("Drop your CSV here or click to browse", type=["csv"],
                              help="Up to 5,000 rows. Ratios use the dataset's 0-1 scale.")
    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    save = c1.checkbox("Save results to assessment history", value=True)
    run = c2.button("Analyse file", type="primary", icon=":material/play_arrow:", use_container_width=True,
                    disabled=upload is None)

if run and upload is not None:
    try:
        with st.spinner(f"Analysing {upload.name}…"):
            result = api.assess_csv(upload.getvalue(), upload.name, save=save)
        st.session_state["batch"] = {"name": upload.name, "result": result,
                                     "rows": pd.read_csv(upload).to_dict("records")}
        st.toast(f"{result['count']} businesses analysed", icon=":material/check_circle:")
    except ApiError as e:
        ui.show_error(e)

batch = st.session_state.get("batch")
if batch:
    res, rows = batch["result"], batch["rows"]
    count = res["count"]
    ui.render('<div class="grid grid-4 stagger mt-20">'
            + ui.kpi("Processed", f"{count:,}", ui.esc(batch["name"]), variant="navy")
            + "".join(ui.kpi(ui.badge(lvl), f"{res['levels'][lvl]:,}",
                             f"{res['levels'][lvl] / count:.0%} of businesses" if count else "0%")
                      for lvl in ui.LEVELS)
            + "</div>")

    ranked = sorted(zip(res["results"], rows), key=lambda t: -t[0]["risk_score"])
    body = [f"""
      <tr style="animation-delay:{min(i, 20) * 25}ms">
        <td><strong>{ui.esc(r['business_name'] or f"Row {r['row']}")}</strong></td><td>{ui.esc(r['sector'] or '–')}</td>
        <td>{ui.badge(r['risk_level'])}</td><td>{ui.score_bar(ui.health(r['risk_score']), r['risk_level'])}</td>
        <td class="num tabular">{r['risk_score'] * 100:.0f}</td>
        <td class="num tabular">{ui.num(src.get('debt_ratio', src.get('Debt ratio %')), 3)}</td>
        <td class="num tabular">{ui.num(src.get('net_income_to_assets', src.get('Net Income to Total Assets')), 3)}</td>
        <td class="wrap">{ui.esc(r['warning_signs'][0] if r['warning_signs'] else 'No warning signs')}</td>
      </tr>""" for i, (r, src) in enumerate(ranked)]
    ui.render(ui.card("Results (highest risk first)",
                    ui.table([("Business", ""), ("Sector", ""), ("Risk level", ""), ("Health score", ""),
                              ("Risk score", "num"), ("Debt ratio", "num"), ("Net income / assets", "num"),
                              ("Main warning", "")], body),
                    extra_class="mt-20"))
    export = pd.DataFrame([{**src, "risk_level": r["risk_level"], "risk_score": r["risk_score"],
                            "health_score": ui.health(r["risk_score"]), "warning_signs": "; ".join(r["warning_signs"])}
                           for r, src in ranked])
    st.download_button("Export results", export.to_csv(index=False), "finsight_batch_results.csv", "text/csv",
                       icon=":material/download:")
