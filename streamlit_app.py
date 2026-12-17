"""FinSight AI: Business Failure Early Warning System (Streamlit dashboard).

Run locally:      streamlit run streamlit_app.py
The dashboard talks to the backend through app/client.py:
  * FINSIGHT_API_URL set (environment or Streamlit secrets): the separately hosted backend API.
  * not set: the same backend runs embedded in this app (model + database), for a single deployment.
"""

import streamlit as st

from app.dashboard import ui

st.set_page_config(page_title="FinSight AI · Business Failure Early Warning", page_icon=str(ui.HERE / "icon.svg"),
                   layout="wide", initial_sidebar_state="expanded")
st.logo(str(ui.HERE / "logo.svg"), size="large", icon_image=str(ui.HERE / "icon.svg"))

VIEWS = "app/dashboard/views"
pages = {
    "Overview": [
        st.Page(f"{VIEWS}/overview.py", title="Dashboard", icon=":material/dashboard:", default=True),
    ],
    "Analyse": [
        st.Page(f"{VIEWS}/assess.py", title="Risk Assessment", icon=":material/task_alt:"),
        st.Page(f"{VIEWS}/simulator.py", title="What-If Simulator", icon=":material/tune:"),
        st.Page(f"{VIEWS}/batch.py", title="Batch Analysis", icon=":material/upload_file:"),
    ],
    "Records": [
        st.Page(f"{VIEWS}/history.py", title="Assessment History", icon=":material/history:"),
        st.Page(f"{VIEWS}/model.py", title="Model Insights", icon=":material/psychology:"),
    ],
}
page = st.navigation(pages)
ui.sidebar_footer()
page.run()
