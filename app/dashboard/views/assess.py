"""Risk Assessment: assess one business and show the full report."""

import streamlit as st

from app.client import ApiError
from app.dashboard import ui

ui.setup_page("Risk Assessment", "Assess a business's risk of failure")
api = ui.get_api()
refs = ui.inputs_by_key()
EXAMPLES = ui.examples()
PRESETS = {  # button label -> (example from the model, name, sector)
    "Healthy": ("Typical healthy company", "Kigali Fresh Foods Ltd", "Retail"),
    "Warning": ("Company to watch (medium risk)", "Umoja Textiles", "Manufacturing"),
    "Distressed": ("Typical company that went bankrupt", "Sunrise Lodge", "Hospitality"),
}
FIELDS = ["business_name", "sector", "period", *refs]
EMPTY = {f"f_{f}": (None if f in refs or f == "sector" else "") for f in FIELDS}
for key, value in EMPTY.items():  # form starts empty; the example buttons fill these keys
    st.session_state.setdefault(key, value)


def fill(preset: str) -> None:
    example, name, sector = PRESETS[preset]
    st.session_state.update({"f_business_name": name, "f_sector": sector, "f_period": "FY2025",
                             **{f"f_{k}": float(v) for k, v in EXAMPLES[example].items()}})


def clear() -> None:
    st.session_state.update(EMPTY)
    st.session_state.pop("last", None)


ui.page_head("Business risk assessment",
             "Enter the business's 4 financial ratios. FinSight AI predicts its risk of failure, "
             "explains which ratios drive it and tells you what to do.")

form_col, result_col = st.columns([1, 1.6], gap="large")

with form_col, st.container(key="card"):
    ui.render('<div class="card-title" style="margin-bottom:6px"><h3>Financial information</h3></div>')
    ui.render('<div class="chip-row">Try an example:</div>')
    chips = st.columns([1, 1, 1.25])
    for col, label in zip(chips, PRESETS):
        col.button(label, on_click=fill, args=(label,), use_container_width=True, key=f"preset_{label}")

    with st.form("assess_form", border=False):
        ui.render('<div class="form-section">Business details</div>')
        name = st.text_input("Business name (optional)", key="f_business_name", max_chars=120,
                             placeholder="e.g. Kigali Fresh Foods Ltd")
        c1, c2 = st.columns(2)
        sector = c1.selectbox("Sector", ui.SECTORS, key="f_sector", placeholder="Select…")
        period = c2.text_input("Period", key="f_period", max_chars=30, placeholder="e.g. FY2025")

        ui.render('<div class="form-section">Financial ratios (dataset scale, 0-1)</div>')
        values = {}
        for key, ref in refs.items():
            values[key] = st.number_input(
                ref["label"], key=f"f_{key}", min_value=0.0, max_value=1.0, step=0.001, format="%.4f",
                placeholder=f"typical healthy {ref['healthy_median']:.3f}",
                help=f"{ref['meaning']} Typical healthy: {ref['healthy_median']:.3f} · typical failed: "
                     f"{ref['failed_median']:.3f} · range in the data: {ref['min']:.3f}–{ref['max']:.3f}.")
        submitted = st.form_submit_button("Predict risk level", type="primary", icon=":material/trending_up:",
                                          use_container_width=True)
    st.button("Clear form", on_click=clear, use_container_width=True, type="tertiary")

if submitted:
    missing = [refs[k]["label"] for k, v in values.items() if v is None]
    if missing:
        st.toast("Please fill in: " + ", ".join(missing), icon=":material/error:")
    else:
        meta = {"business_name": name.strip() or None, "sector": sector, "period": (period or "").strip() or None}
        try:
            with st.spinner("Analysing…"):
                report = api.assess({**meta, **values})
            st.session_state["last"] = {"ratios": values, "meta": meta, "report": report}
            st.toast(f"Assessment saved – {ui.LEVEL_TEXT[report['risk_level']]}", icon=":material/check_circle:")
        except ApiError as e:
            ui.show_error(e)

with result_col:
    last = st.session_state.get("last")
    if not last:
        ui.render(ui.empty_state("No assessment yet",
                               "Fill in the ratios on the left, or pick an example, then press <strong>Predict risk level</strong>."))
    else:
        ui.render_report(last["report"], last["meta"])
        if st.button("Try what-if scenarios", icon=":material/tune:"):
            st.session_state["sim_base"] = {"ratios": last["ratios"], "meta": last["meta"]}
            st.switch_page("app/dashboard/views/simulator.py")
