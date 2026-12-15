"""Streamlit entry point for FinSight AI."""

import streamlit as st


st.set_page_config(page_title="FinSight AI", page_icon="📊", layout="wide")
st.title("FinSight AI")
st.write("Financial distress risk analysis")
st.info(
    "Project scaffold ready. Add a validated dataset and implement the model "
    "before enabling predictions."
)
