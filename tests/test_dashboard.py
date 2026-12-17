"""Tests for the Streamlit dashboard: every page renders without errors, and the main flows
(assess a business, simulate, history) work against the backend (embedded mode, temporary database)."""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
VIEWS = ROOT / "app" / "dashboard" / "views"
PAGES = ["overview", "assess", "simulator", "batch", "history", "model"]


@pytest.fixture(scope="module", autouse=True)
def temp_database(tmp_path_factory):
    old = {k: os.environ.get(k) for k in ("DATABASE_URL", "FINSIGHT_API_URL")}
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_path_factory.mktemp('dash') / 'dash.db').as_posix()}"
    os.environ.pop("FINSIGHT_API_URL", None)
    from app.dashboard import ui
    ui.get_api.clear()       # a fresh embedded backend on the temporary database
    ui.model_info.clear()
    yield
    ui.get_api.clear()
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def run(page: str, **state) -> AppTest:
    at = AppTest.from_file(str(VIEWS / f"{page}.py"), default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    return at.run()


def test_main_app_starts():
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
    assert not at.exception
    assert not at.error


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(page):
    at = run(page)
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]


def test_assess_with_example_then_history_and_simulator():
    at = run("assess")
    at.button(key="preset_Distressed").click().run()
    assert at.session_state["f_business_name"] == "Sunrise Lodge"
    next(b for b in at.button if b.label == "Predict risk level").click().run()
    assert not at.exception
    last = at.session_state["last"]
    assert last["report"]["risk_level"] == "High"
    assert last["report"]["id"], "the assessment should be saved in the database"

    history = run("history")
    assert not history.exception
    assert any("Sunrise Lodge" in str(o) for o in history.selectbox[-1].options)

    sim = run("simulator", last=last)
    assert not sim.exception
    debt = next(s for s in sim.slider if s.label == "Debt ratio")
    debt.set_value(debt.min).run()       # pay back debt
    assert not sim.exception
    assert not sim.error


def test_form_rejects_missing_ratios():
    at = run("assess")
    next(b for b in at.button if b.label == "Predict risk level").click().run()
    assert not at.exception
    assert "last" not in at.session_state
    assert any("Please fill in" in t.value for t in at.toast)


def test_clear_form():
    at = run("assess")
    at.button(key="preset_Healthy").click().run()
    next(b for b in at.button if b.label == "Clear form").click().run()
    assert at.session_state["f_business_name"] == ""
    assert at.session_state["f_debt_ratio"] is None
