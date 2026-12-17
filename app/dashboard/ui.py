"""Shared pieces of the FinSight AI dashboard: backend connection, page frame and the HTML
components of the dashboard design (badges, KPI tiles, gauge, charts, tables, the risk report).

The dashboard only talks to the backend through ``app.client.FinSightClient``.
"""

from __future__ import annotations

import html
import math
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import streamlit as st

from app.client import ApiError, FinSightClient

HERE = Path(__file__).resolve().parent
LEVELS = ("Low", "Medium", "High")
LEVEL_COLOR = {"Low": "#16A34A", "Medium": "#EAB308", "High": "#DC2626"}
LEVEL_TEXT = {"Low": "Low risk", "Medium": "Medium risk", "High": "High risk"}
NAVY = "#123A63"
SECTORS = ["Retail", "Manufacturing", "Agriculture", "Services", "Technology", "Hospitality",
           "Construction", "Transport", "Other"]

ICON = {
    "Low": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>',
    "Medium": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="7" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    "High": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    "check": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/></svg>',
    "alert": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="7" x2="12" y2="13"/><line x1="12" y1="17" x2="12" y2="17"/></svg>',
    "info": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="12" y1="7" x2="12" y2="7"/></svg>',
    "building": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 21h18"/><path d="M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/></svg>',
    "heart": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/></svg>',
    "target": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></svg>',
    "chart": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/></svg>',
}

# Wording for the report. The model gives the warning signs and advice; these frame them.
HEADLINE = {
    "Low": "No warning signs: the business looks financially healthy",
    "Medium": "Some warning signs: review the accounts soon",
    "High": "Strong warning signs: act now",
}
SUMMARY = {
    "Low": "Its ratios look like those of companies that stayed in business. Keep checking them every period.",
    "Medium": "Some of its ratios look like those of companies that later failed. Deal with the points below before they get worse.",
    "High": "Its ratios look like those of companies that went bankrupt. Act on the points below now and review the accounts with an adviser.",
}
PRIORITY = {"High": "Critical", "Medium": "Urgent", "Low": "Recommended"}
STRENGTH_TEXT = {
    "net_income_to_assets": "Profit after interest is solid for the size of the business.",
    "debt_ratio": "Debt is low compared with what the business owns.",
    "cash_flow_to_assets": "The business generates healthy cash for its size.",
    "asset_turnover": "Sales are strong compared with what the business owns.",
}
STATUS_WORD = {"Low": "Good", "Medium": "Watch", "High": "Critical"}
WARNING_PUSH = 0.25  # same rule as the model: a push above this is a warning sign


# ------------------------------------------------------------------ formatting
def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def pct(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value * 100:.{digits}f}%"


def num(value: float | None, digits: int = 2) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def health(risk_score: float | None) -> float | None:
    """Health score shown to users: 0-100, higher = healthier."""
    return None if risk_score is None else round((1 - risk_score) * 100, 1)


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "–"
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d %b %Y, %H:%M")
    except ValueError:
        return iso


def initials(name: str | None) -> str:
    words = [w for w in (name or "?").split() if w]
    return "".join(w[0].upper() for w in words[:2]) or "?"


def status_of(push: float) -> str:
    """Low / Medium / High for one ratio, from its push on the risk."""
    return "High" if push > WARNING_PUSH else "Medium" if push > 0 else "Low"


def render(markup: str) -> None:
    """Show a piece of the design. st.markdown keeps inline SVG (icons, gauge, charts), which st.html
    strips. Whitespace between tags is removed so Markdown never reads indented HTML as a code block."""
    st.markdown(re.sub(r">\s+<", "><", markup.strip()).replace("\n", " "), unsafe_allow_html=True)


# ------------------------------------------------------------------ backend
@st.cache_resource(show_spinner="Connecting to the FinSight backend…")
def get_api() -> FinSightClient:
    """One client for the whole app. Remote backend if FINSIGHT_API_URL is set
    (environment or Streamlit secrets), otherwise the backend runs embedded."""
    return FinSightClient()


@st.cache_data(ttl=300, show_spinner=False)
def model_info() -> dict:
    return get_api().model_info()


@st.cache_data(ttl=3600, show_spinner=False)
def examples() -> dict:
    return get_api().examples()


def inputs_by_key() -> dict[str, dict]:
    return {i["key"]: i for i in model_info()["inputs"]}


# ------------------------------------------------------------------ page frame
@lru_cache(maxsize=1)
def _css() -> str:
    return (HERE / "styles.css").read_text(encoding="utf-8")


def setup_page(title: str, crumb: str) -> dict | None:
    """Styles, top bar with the backend status. Returns /health, or None if the backend is unreachable."""
    st.markdown(f"<style>{_css()}</style>", unsafe_allow_html=True)
    try:
        status = get_api().health()
    except ApiError as e:
        status = None
        error = str(e)
    if status and status.get("status") == "ok":
        db = status["database"]["type"]
        dot, text = "ok", f"AI model online · {db} database connected"
    elif status:
        dot, text = "err", "Backend degraded: " + ("database offline" if not status["database"]["connected"] else "model not loaded")
    else:
        dot, text = "err", "Backend offline"
    api = get_api()
    render(f"""
      <header class="topbar">
        <div><h1>{esc(title)}</h1><div class="crumb">{esc(crumb)}</div></div>
        <div class="topbar-right">
          <span class="status-pill" title="Backend: {esc(api.location)}">
            <span class="status-dot {dot}"></span><span class="txt">{esc(text)}</span></span>
        </div>
      </header>""")
    if status is None:
        st.error(f"The dashboard cannot reach the backend. {error}")
        st.stop()
    return status


def page_head(title: str, text: str) -> None:
    render(f'<div class="page-head"><h2>{esc(title)}</h2><p>{text}</p></div>')


def sidebar_footer() -> None:
    api = get_api()
    mode = "Backend: remote API" if api.mode == "remote" else "Backend: embedded"
    st.sidebar.markdown(f"""
      <div class="sidebar-foot"><strong>Applied AI Training · Group 1</strong>
      Predicting business financial distress early.<br><span style="opacity:.8">{esc(mode)}</span></div>""",
                        unsafe_allow_html=True)


def show_error(e: Exception) -> None:
    st.toast(str(e), icon=":material/error:")
    st.error(str(e))


# ------------------------------------------------------------------ small components
def badge(level: str, extra: str = "") -> str:
    return f'<span class="badge {level} {extra}">{ICON[level]}{LEVEL_TEXT[level]}</span>'


def kpi(label: str, value: str, sub: str = "", icon: str = "", variant: str = "", icon_style: str = "",
        small: bool = False) -> str:
    icon_html = f'<div class="kpi-icon" style="{icon_style}">{ICON[icon]}</div>' if icon else ""
    return (f'<div class="card kpi {variant}">{icon_html}<div class="kpi-label">{label}</div>'
            f'<div class="kpi-value tabular{" small" if small else ""}">{value}</div><div class="kpi-sub">{sub}</div></div>')


def card(title: str, body: str, hint: str = "", extra_class: str = "") -> str:
    hint_html = f'<span class="hint">{hint}</span>' if hint else ""
    return f'<div class="card {extra_class}"><div class="card-title"><h3>{esc(title)}</h3>{hint_html}</div>{body}</div>'


def notice(text: str, icon: str = "info") -> str:
    return f'<div class="notice">{ICON[icon]}<div>{text}</div></div>'


def empty_state(title: str, text: str, icon: str = "chart") -> str:
    return f'<div class="card empty-state"><div class="es-icon">{ICON[icon]}</div><h3>{esc(title)}</h3><p>{text}</p></div>'


def score_bar(health_score: float | None, level: str) -> str:
    width = 0 if health_score is None else max(0, min(100, health_score))
    return (f'<span class="score-bar"><span class="mini"><i style="width:{width}%;background:{LEVEL_COLOR[level]}"></i>'
            f'</span><span class="tabular">{num(health_score, 1)}</span></span>')


def table(headers: list[tuple[str, str]], rows: list[str]) -> str:
    head = "".join(f'<th class="{cls}">{esc(h)}</th>' for h, cls in headers)
    body = "".join(rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


# ------------------------------------------------------------------ charts (SVG)
def gauge(score: float, level: str, thresholds: dict, caption: str = "Risk score") -> str:
    """Semicircle 0-100 risk score with the Low / Medium / High zones."""
    cx, cy, r = 120, 120, 92
    length = math.pi * r
    arc = f"M {cx - r} {cy} A {r} {r} 0 0 1 {cx + r} {cy}"

    def zone(start: float, end: float, color: str) -> str:
        return (f'<path d="{arc}" fill="none" stroke="{color}" stroke-width="18" '
                f'stroke-dasharray="{length * (end - start) - 2:.1f} {length:.1f}" stroke-dashoffset="{-length * start:.1f}" opacity=".22"/>')

    score = max(0.0, min(1.0, score))
    return f"""
      <svg viewBox="0 0 240 150" role="img" aria-label="{caption} {score * 100:.0f} out of 100, {LEVEL_TEXT[level]}">
        {zone(0, thresholds['medium'], LEVEL_COLOR['Low'])}{zone(thresholds['medium'], thresholds['high'], LEVEL_COLOR['Medium'])}{zone(thresholds['high'], 1, LEVEL_COLOR['High'])}
        <path class="gauge-arc" d="{arc}" fill="none" stroke="{LEVEL_COLOR[level]}" stroke-width="18" stroke-linecap="round"
              stroke-dasharray="{length:.1f}" stroke-dashoffset="{length * (1 - score):.1f}" style="--len:{length:.1f}"/>
        <g class="gauge-needle" style="transform: rotate({-90 + 180 * score:.1f}deg)">
          <line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - r + 26}" stroke="{NAVY}" stroke-width="3.5" stroke-linecap="round"/>
        </g>
        <circle cx="{cx}" cy="{cy}" r="9" fill="{NAVY}" stroke="#fff" stroke-width="3"/>
        <text x="{cx - r}" y="{cy + 22}" text-anchor="middle" class="axis-text">0</text>
        <text x="{cx + r}" y="{cy + 22}" text-anchor="middle" class="axis-text">100</text>
        <text x="{cx}" y="{cy - 30}" text-anchor="middle" class="gauge-value">{score * 100:.0f}</text>
        <text x="{cx}" y="{cy + 26}" text-anchor="middle" class="gauge-caption">{esc(caption)}</text>
      </svg>"""


def donut(dist: dict[str, int]) -> str:
    total = sum(dist.get(lvl, 0) for lvl in LEVELS)
    r = 70
    circ = 2 * math.pi * r
    offset, segs = 0.0, []
    for lvl in LEVELS:
        if not total or not dist.get(lvl):
            continue
        frac = dist[lvl] / total
        gap = 3 if frac < 1 else 0
        segs.append(
            f'<circle class="donut-seg" cx="90" cy="90" r="{r}" fill="none" stroke="{LEVEL_COLOR[lvl]}" stroke-width="24" '
            f'stroke-dasharray="{max(0, frac * circ - gap):.1f} {circ:.1f}" stroke-dashoffset="{-offset:.1f}" '
            f'transform="rotate(-90 90 90)" style="--c:{circ:.1f}"><title>{LEVEL_TEXT[lvl]}: {dist[lvl]} businesses ({frac:.0%})</title></circle>')
        offset += frac * circ
    if not segs:
        segs.append(f'<circle cx="90" cy="90" r="{r}" fill="none" stroke="rgba(18,58,99,.08)" stroke-width="24"/>')
    legend = "".join(
        f'<div class="legend-item"><span class="sw" style="background:{LEVEL_COLOR[lvl]}"></span>{badge(lvl)}'
        f'<span class="lv tabular">{dist.get(lvl, 0)} <span class="muted" style="font-weight:500">'
        f'({(dist.get(lvl, 0) / total if total else 0):.0%})</span></span></div>'
        for lvl in LEVELS)
    return f"""
      <div class="donut-wrap">
        <svg viewBox="0 0 180 180" role="img" aria-label="Risk distribution">
          {''.join(segs)}
          <text x="90" y="88" text-anchor="middle" style="font-size:30px;font-weight:800;fill:{NAVY}">{total}</text>
          <text x="90" y="108" text-anchor="middle" class="axis-text">assessed</text>
        </svg>
        <div class="legend">{legend}</div>
      </div>"""


def line_chart(points: list[dict], label: str = "Average health score") -> str:
    """points: [{"label", "value" (0-100), "extra"}]."""
    if not points:
        return '<div class="empty-state" style="padding:36px"><p>No data yet. Run an assessment to start tracking trends.</p></div>'
    W, H, mt, mr, mb, ml = 640, 240, 14, 16, 30, 38
    iw, ih = W - ml - mr, H - mt - mb

    def x(i: int) -> float:
        return ml + (iw / 2 if len(points) == 1 else i / (len(points) - 1) * iw)

    def y(v: float) -> float:
        return mt + ih - (v / 100) * ih

    line = " ".join(f"{'L' if i else 'M'}{x(i):.1f},{y(p['value']):.1f}" for i, p in enumerate(points))
    area = f"{line} L{x(len(points) - 1):.1f},{mt + ih} L{x(0):.1f},{mt + ih} Z"
    every = math.ceil(len(points) / 7)
    grid = "".join(f'<line class="grid-line" x1="{ml}" x2="{W - mr}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                   f'<text class="axis-text" x="{ml - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{t}</text>' for t in (0, 25, 50, 75, 100))
    xlabels = "".join(f'<text class="axis-text" x="{x(i):.1f}" y="{H - 8}" text-anchor="middle">{esc(p["label"])}</text>'
                      for i, p in enumerate(points) if i % every == 0 or i == len(points) - 1)
    dots = "".join(f'<circle cx="{x(i):.1f}" cy="{y(p["value"]):.1f}" r="5" fill="{NAVY}" stroke="#fff" stroke-width="2">'
                   f'<title>{esc(p["label"])}: {esc(label)} {p["value"]:.1f}{" · " + esc(p.get("extra")) if p.get("extra") else ""}</title></circle>'
                   for i, p in enumerate(points))
    return f"""
      <div class="chart"><svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)} over time">
        <defs><linearGradient id="areaG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{NAVY}" stop-opacity=".18"/><stop offset="1" stop-color="{NAVY}" stop-opacity="0"/></linearGradient></defs>
        {grid}{xlabels}
        <path class="fade-in" d="{area}" fill="url(#areaG)"/>
        <path class="draw" pathLength="1" d="{line}" fill="none" stroke="{NAVY}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
        <g class="fade-in">{dots}</g>
      </svg></div>"""


def hbars(rows: list[dict], max_value: float | None = None, wide: bool = False) -> str:
    """rows: [{"label", "value", "display", "tip", "color"}]."""
    if not rows:
        return '<p class="muted">No data yet.</p>'
    mx = max_value or max(max(r["value"] for r in rows), 1e-9)
    return f'<div class="hbar{" wide" if wide else ""}">' + "".join(
        f'<div class="hbar-row" title="{esc(r.get("tip", ""))}"><span class="hb-label">{esc(r["label"])}</span>'
        f'<div class="bar-track" style="height:12px;background:transparent"><div class="hbar-fill" '
        f'style="width:{max(1.0, max(0.0, r["value"]) / mx * 100):.1f}%;background:{r.get("color", NAVY)}"></div></div>'
        f'<span class="hb-val tabular">{esc(r.get("display", r["value"]))}</span></div>'
        for r in rows) + "</div>"


# ------------------------------------------------------------------ the risk report
def report_hero(report: dict, meta: dict, thresholds: dict) -> str:
    level = report["risk_level"]
    ratios = {r["key"]: r for r in report["ratios"]}
    sub = " · ".join(esc(v) for v in (meta.get("business_name") or "This business", meta.get("sector"), meta.get("period")) if v)
    return f"""
      <div class="card result-hero {level}">
        <div class="gauge-wrap">{gauge(report['risk_score'], level, thresholds)}</div>
        <div class="result-meta">
          {badge(level, 'lg pulse')}
          <h3>{esc(HEADLINE[level])}</h3>
          <p>{sub}</p>
          <div class="meta-stats">
            <div><div class="ms-label">Health score</div><div class="ms-value tabular">{num(health(report['risk_score']), 1)}</div></div>
            <div><div class="ms-label">Risk score</div><div class="ms-value tabular">{report['risk_score'] * 100:.0f}/100</div></div>
            <div><div class="ms-label">Debt ratio</div><div class="ms-value tabular">{num(ratios['debt_ratio']['value'], 3)}</div></div>
            <div><div class="ms-label">Net income / assets</div><div class="ms-value tabular">{num(ratios['net_income_to_assets']['value'], 3)}</div></div>
          </div>
        </div>
      </div>"""


def report_recommendations(report: dict) -> str:
    level = report["risk_level"]
    warnings_ = [r for r in report["ratios"] if r["is_warning"]]
    strengths = [r for r in report["ratios"] if r["push"] < -WARNING_PUSH]
    alerts = "".join(
        f'<div class="alert-item {status_of(r["push"]).lower()}">{ICON["alert"]}<div><strong>{esc(r["label"])}</strong>{esc(text)}</div></div>'
        for r, text in zip(warnings_, report["warning_signs"]))
    actions = "".join(
        f'<div class="action"><div class="num">{i}</div><div><h5>{esc(r["label"])} <span class="prio {PRIORITY[level]}">{PRIORITY[level]}</span></h5>'
        f'<p>{esc(advice)}</p></div></div>'
        for i, (r, advice) in enumerate(zip(warnings_, report["advice"]), start=1))
    if not actions:
        actions = ('<div class="action"><div class="num">1</div><div><h5>Keep monitoring <span class="prio">Recommended</span></h5>'
                   '<p>Re-run the assessment with every new set of accounts to catch changes early.</p></div></div>')
    strengths_html = "".join(
        f'<div class="alert-item strength">{ICON["check"]}<div><strong>{esc(r["label"])}</strong>{esc(STRENGTH_TEXT[r["key"]])}</div></div>'
        for r in strengths)
    out_of_range = ""
    if report.get("out_of_range"):
        out_of_range = notice("Some values are outside the range seen in training ("
                              + esc(", ".join(report["out_of_range"])) + "), so this result is less certain.", "alert")
    return f"""
      <div class="card">
        <div class="card-title"><h3>Recommendations: what you should do</h3></div>
        <div class="rec-banner {level}"><div class="rb-icon">{ICON[level]}</div>
          <div><h4>{esc(HEADLINE[level])}</h4><p>{esc(SUMMARY[level])}</p></div></div>
        {out_of_range}
        {'<div class="sub-head">Warning signs found in the ratios</div>' + alerts if alerts else ''}
        <div class="sub-head">Action plan</div>
        <div class="actions">{actions}</div>
        {'<div class="sub-head">Strengths to keep</div>' + strengths_html if strengths_html else ''}
        <p class="muted" style="font-size:12.5px;margin:16px 0 0">{esc(report['disclaimer'])}</p>
      </div>"""


def report_indicators(report: dict) -> str:
    ref = inputs_by_key()
    order = list(ref)
    rows = []
    for r in sorted(report["ratios"], key=lambda r: order.index(r["key"])):
        lo, hi = ref[r["key"]]["min"], ref[r["key"]]["max"]

        def scale(v: float) -> float:
            return max(0.0, min(100.0, (v - lo) / (hi - lo) * 100))

        status = status_of(r["push"])
        tip = (f"This business: {r['value']:.3f} (higher than {r['percentile']:.0f}% of companies). "
               f"Typical healthy: {r['healthy_median']:.3f}. Typical failed: {r['failed_median']:.3f}.")
        rows.append(f"""
          <div class="ind-row" title="{esc(tip)}">
            <div class="ind-head"><span>{esc(r['label'])}</span><span class="tabular">{r['value']:.3f} ·
              <span style="color:var(--{status.lower()}-text);font-weight:650">{STATUS_WORD[status]}</span></span></div>
            <div class="bar-track"><div class="bar-fill" style="width:{max(2.0, scale(r['value'])):.1f}%;background:{LEVEL_COLOR[status]}"></div>
              <span class="bench-mark" style="left:{scale(r['healthy_median']):.1f}%"></span>
              <span class="bench-mark failed" style="left:{scale(r['failed_median']):.1f}%"></span></div>
            <div class="ind-foot">Higher than {r['percentile']:.0f}% of companies</div>
          </div>""")
    return card("Key financial indicators", f'<div class="indicator-list">{"".join(rows)}</div>',
                hint="● typical healthy · ■ typical failed")


def report_drivers(report: dict) -> str:
    max_push = max((abs(r["push"]) for r in report["ratios"]), default=0.01) or 0.01
    rows = []
    for r in report["ratios"]:
        up = r["push"] >= 0
        width = abs(r["push"]) / max_push * 50
        tip = f"{r['label']} {'raises' if up else 'lowers'} the risk ({r['push']:+.2f})"
        rows.append(
            f'<div class="contrib-row" title="{esc(tip)}"><span class="c-label">{esc(r["label"])}</span>'
            f'<div class="contrib-track"><div class="contrib-bar {"up" if up else "down"}" style="width:{width:.1f}%"></div></div>'
            f'<span class="c-val tabular" style="color:{"var(--high-text)" if up else "var(--low-text)"}">{r["push"]:+.2f}</span></div>')
    legend = ('<div class="contrib-legend"><span><i style="background:var(--high)"></i>Increases risk</span>'
              '<span><i style="background:var(--low)"></i>Reduces risk</span><span>Compared with an average company</span></div>')
    return card("What drives this risk", f'<div class="contrib">{"".join(rows)}</div>{legend}', hint="Push of each ratio on the risk")


def render_report(report: dict, meta: dict) -> None:
    """The full assessment report, as on the Risk Assessment page."""
    thresholds = model_info()["thresholds"]
    render(f'<div class="stagger">{report_hero(report, meta, thresholds)}</div>')
    render(report_recommendations(report))
    render(f'<div class="grid grid-auto">{report_indicators(report)}{report_drivers(report)}</div>')
