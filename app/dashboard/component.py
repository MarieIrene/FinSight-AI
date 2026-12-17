"""Shows the FinSight dashboard (app/dashboard/frontend: the dashboard team's HTML, CSS and JS)
inside Streamlit, and answers its requests through the backend.

How a request travels: the page calls ``api("/api/predict", ...)`` -> bridge.js sends it as the
component's value -> this module runs it with DashboardAdapter (FinSightClient -> REST API -> model
and database) -> the answer goes back to the page in the component's arguments.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from app.client import FinSightClient
from app.dashboard.adapter import DashboardAdapter

FRONTEND = Path(__file__).resolve().parent / "frontend"
KEY = "finsight_dashboard"
MAX_REMEMBERED = 300  # answers kept per browser session, so a repeated request is never run twice

_dashboard = components.declare_component("finsight_dashboard", path=str(FRONTEND))

# Let the dashboard fill the browser window, like the standalone web app it was designed as.
FULL_SCREEN_CSS = """
<style>
  [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"],
  [data-testid="stStatusWidget"], [data-testid="stSidebar"], footer { display: none !important; }
  .block-container, [data-testid="stMainBlockContainer"] { padding: 0 !important; max-width: 100% !important; }
  iframe[title*="finsight_dashboard"] {
    position: fixed !important; inset: 0 !important; width: 100vw !important; height: 100vh !important;
    border: 0 !important; z-index: 1000;
  }
</style>
"""


@st.cache_resource(show_spinner="Starting FinSight AI…")
def get_adapter() -> DashboardAdapter:
    """One backend connection for the app: remote API if FINSIGHT_API_URL is set, otherwise embedded."""
    return DashboardAdapter(FinSightClient())


def answer_requests(adapter: DashboardAdapter, message: dict | None) -> dict:
    """Run the requests in the page's latest message that have not been run yet; return their answers."""
    done: dict = st.session_state.setdefault("_finsight_answers", {})
    requests = (message or {}).get("requests", [])
    for req in requests:
        rid = req.get("id")
        if rid and rid not in done:
            done[rid] = adapter.handle(req.get("path", ""), req.get("method", "GET"), req.get("body"))
    while len(done) > MAX_REMEMBERED:
        done.pop(next(iter(done)))
    return {req["id"]: done[req["id"]] for req in requests if req.get("id") in done}


def render() -> None:
    st.markdown(FULL_SCREEN_CSS, unsafe_allow_html=True)
    responses = answer_requests(get_adapter(), st.session_state.get(KEY))
    _dashboard(responses=responses, key=KEY, default=None)
