"""FinSight AI: Business Failure Early Warning System.

Run:  streamlit run streamlit_app.py

The dashboard (app/dashboard/frontend, by the dashboard team) runs full-screen inside this app and
talks to the backend through app/client.py:
  * FINSIGHT_API_URL set (environment or Streamlit secrets): the separately hosted backend API.
  * not set: the same backend (API + model + database) runs embedded in this app.
"""

import streamlit as st

from app.dashboard import component

st.set_page_config(page_title="FinSight AI — Business Failure Early Warning System", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")
component.render()
