"""What-If Simulator: move the ratios and watch the risk change. Nothing is saved."""

import streamlit as st

from app.client import ApiError
from app.dashboard import ui

ui.setup_page("What-If Simulator", "Test scenarios before you act")
api = ui.get_api()
refs = ui.inputs_by_key()
info = ui.model_info()


def slider_range(key: str) -> tuple[float, float]:
    return round(refs[key]["min"], 3), round(refs[key]["max"], 3)


def clamp(key: str, value: float) -> float:
    lo, hi = slider_range(key)
    return min(max(float(value), lo), hi)


def set_base(ratios: dict, meta: dict) -> None:
    ratios = {k: float(ratios[k]) for k in refs}
    st.session_state["sim_base"] = {"ratios": ratios, "meta": meta}
    for k, v in ratios.items():
        st.session_state[f"sim_{k}"] = clamp(k, v)


def reset() -> None:
    base = st.session_state["sim_base"]
    set_base(base["ratios"], base["meta"])


def use_last() -> None:
    last = st.session_state.get("last")
    if not last:
        st.toast("No assessment yet. Run one on the Risk Assessment page first.", icon=":material/error:")
        return
    set_base(last["ratios"], last["meta"])


# Base scenario: sent from another page, the last assessment, or the medium-risk example
if "sim_base" not in st.session_state:
    last = st.session_state.get("last")
    if last:
        set_base(last["ratios"], last["meta"])
    else:
        set_base(ui.examples()["Company to watch (medium risk)"], {"business_name": "Example: company to watch"})
base = st.session_state["sim_base"]
for k, v in base["ratios"].items():  # sliders not yet created in this session
    st.session_state.setdefault(f"sim_{k}", clamp(k, v))

head, b1, b2 = st.columns([3, 1, 1], vertical_alignment="bottom")
with head:
    ui.page_head("What-if simulator",
                 "See how changes in the ratios would move the risk level, for example paying back debt or growing sales. "
                 "Simulations are not saved.")
b1.button("Use last assessment", on_click=use_last, use_container_width=True)
b2.button("Reset sliders", on_click=reset, use_container_width=True, type="tertiary")

left, right = st.columns([1, 1.4], gap="large")
with left, st.container(key="card"):
    ui.render(f'<div class="card-title"><h3>Adjust ratios</h3><span class="hint">Base: '
            f'{ui.esc(base["meta"].get("business_name") or "last assessment")}</span></div>')
    values = {}
    for key, ref in refs.items():
        lo, hi = slider_range(key)
        values[key] = st.slider(ref["label"], min_value=lo, max_value=hi, step=0.001, format="%.3f",
                                key=f"sim_{key}", help=ref["meaning"])
        delta = values[key] - base["ratios"][key]
        ui.render(f'<div class="field-help">Base {base["ratios"][key]:.3f} · change '
                f'<strong style="color:var(--navy)">{delta:+.3f}</strong> · typical healthy {ref["healthy_median"]:.3f}</div>')

try:
    sim = api.assess(values, save=False)
    before = api.assess(base["ratios"], save=False)
except ApiError as e:
    ui.show_error(e)
    st.stop()

with right:
    level, base_level = sim["risk_level"], before["risk_level"]
    h_before, h_after = ui.health(before["risk_score"]), ui.health(sim["risk_score"])
    diff = h_after - h_before
    arrow_color = "var(--low-text)" if diff >= 0 else "var(--high-text)"
    ui.render(ui.card(
        "Simulated result",
        f'<div class="gauge-wrap">{ui.gauge(sim["risk_score"], level, info["thresholds"])}</div>'
        f'<div class="sim-compare"><div class="sc-box"><div class="sc-label">Current health score</div>'
        f'<div class="sc-val tabular">{h_before:.1f}</div></div>'
        f'<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#123A63" stroke-width="2.4" stroke-linecap="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>'
        f'<div class="sc-box"><div class="sc-label">Simulated health score</div><div class="sc-val tabular">{h_after:.1f} '
        f'<span style="font-size:13px;color:{arrow_color}">{"▲" if diff >= 0 else "▼"} {abs(diff):.1f}</span></div></div></div>',
        hint=ui.badge(level)))
    if level != base_level:
        title = f"This scenario moves the business from {ui.LEVEL_TEXT[base_level]} to {ui.LEVEL_TEXT[level]}"
    else:
        title = f"Risk level stays: {ui.LEVEL_TEXT[level]}"
    alerts = "".join(f'<div class="alert-item {ui.status_of(r["push"]).lower()}">{ui.ICON["alert"]}<div>'
                     f'<strong>{ui.esc(r["label"])}</strong>{ui.esc(text)}</div></div>'
                     for r, text in zip([r for r in sim["ratios"] if r["is_warning"]], sim["warning_signs"]))
    if not alerts:
        alerts = (f'<div class="alert-item strength">{ui.ICON["check"]}<div><strong>No warning signs</strong>'
                  'None of the ratios pushes the risk up much in this scenario.</div></div>')
    ui.render(ui.card("What this scenario means",
                    f'<div class="rec-banner {level}" style="margin-bottom:12px"><div class="rb-icon">{ui.ICON[level]}</div>'
                    f'<div><h4>{ui.esc(title)}</h4><p>{ui.esc(ui.SUMMARY[level])}</p></div></div>{alerts}'))
