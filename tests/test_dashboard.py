"""Tests for the dashboard's connection to the backend: the adapter that answers every request the
dashboard page makes (frontend/app.js), the request bookkeeping of the Streamlit component, and the
app starting up. The page itself (HTML/CSS/JS) was checked in a real browser."""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "app" / "dashboard" / "frontend"


@pytest.fixture(scope="module")
def adapter(tmp_path_factory):
    old = {k: os.environ.get(k) for k in ("DATABASE_URL", "FINSIGHT_API_URL")}
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_path_factory.mktemp('dash') / 'dash.db').as_posix()}"
    os.environ.pop("FINSIGHT_API_URL", None)
    from app.client import FinSightClient
    from app.dashboard.adapter import DashboardAdapter
    yield DashboardAdapter(FinSightClient())   # embedded backend on a temporary database
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ok(response):
    assert response["ok"], response
    return response["body"]


def test_frontend_files_present():
    for name in ("index.html", "styles.css", "app.js", "bridge.js"):
        assert (FRONTEND / name).exists(), name
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert '<script src="bridge.js' in html and 'href="styles.css' in html and 'href="overrides.css' in html
    assert html.count('id="donut"') == 1 and html.index('id="donut"') > html.index('id="page-assess"')  # on Risk Assessment
    for key in ("net_income_to_assets", "debt_ratio", "cash_flow_to_assets", "asset_turnover"):
        assert f'name="{key}"' in html


def test_health_and_model(adapter):
    h = ok(adapter.handle("/api/health"))
    assert h["model_ready"] and h["database_connected"]
    m = ok(adapter.handle("/api/model"))
    assert m["thresholds"] == {"medium": 0.2, "high": 0.71}
    assert set(m["presets"]) == {"healthy", "warning", "distressed"}
    assert [i["key"] for i in m["inputs"]] == ["net_income_to_assets", "debt_ratio", "cash_flow_to_assets", "asset_turnover"]
    metrics = m["metrics"]
    assert metrics["recall"] == pytest.approx(42 / 44)            # warned (Medium or High)
    assert metrics["accuracy"] == pytest.approx(1262 / 1364)       # High = predicted failure: 92.5%
    assert metrics["caught_high"] == 32
    assert len(metrics["roc_curve"]["fpr"]) == len(metrics["roc_curve"]["tpr"]) > 10
    assert metrics["n_samples"] == 6819 and not metrics["synthetic"]


def test_predict_presets(adapter):
    presets = ok(adapter.handle("/api/model"))["presets"]
    levels = {name: ok(adapter.handle("/api/predict", "POST", p))["risk_level"] for name, p in presets.items()}
    assert levels == {"healthy": "Low", "warning": "Medium", "distressed": "High"}

    res = ok(adapter.handle("/api/predict?save=false", "POST", presets["distressed"]))
    assert res["id"] is None
    assert res["recommendations"]["actions"][0]["title"].startswith("This week")
    assert res["status"]["debt_ratio"] == "High"
    assert res["contributions"][0]["feature"] == "debt_ratio" and res["contributions"][0]["impact"] > 0
    assert 0 <= res["health_score"] <= 100


def test_predict_bad_input(adapter):
    r = adapter.handle("/api/predict", "POST", {"debt_ratio": 0.1})
    assert not r["ok"] and r["status"] == 422


def test_batch_history_detail_delete(adapter):
    demo = (ROOT / "data" / "demo" / "demo_businesses.csv").read_text(encoding="utf-8")
    batch = ok(adapter.handle("/api/predict/batch?save=true", "POST", {"filename": "demo.csv", "content": demo}))
    assert batch["processed"] == 15 and batch["summary"] == {"Low": 8, "Medium": 3, "High": 4}
    assert all(set(r["indicators"]) == {"net_income_to_assets", "debt_ratio", "cash_flow_to_assets", "asset_turnover"}
               for r in batch["results"])

    rows = ok(adapter.handle("/api/assessments?risk_level=High"))
    assert rows and all(r["risk_level"] == "High" for r in rows)
    assert ok(adapter.handle("/api/assessments?search=Kivu"))[0]["business_name"] == "Kivu Coffee Co"

    detail = ok(adapter.handle(f"/api/assessments/{rows[0]['id']}"))
    assert detail["result"]["risk_level"] == "High" and detail["result"]["recommendations"]["actions"]

    stats = ok(adapter.handle("/api/stats"))
    assert stats["total"] >= 15 and stats["recent"] and stats["sectors"] and stats["trend"]

    ok(adapter.handle(f"/api/assessments/{rows[0]['id']}", "DELETE"))
    assert not adapter.handle(f"/api/assessments/{rows[0]['id']}")["ok"]
    assert ok(adapter.handle("/api/template.csv"))["csv"].startswith("business_name,")
    assert ok(adapter.handle("/api/assessments", "DELETE"))["deleted"] >= 1


def test_unknown_request(adapter):
    assert adapter.handle("/api/nothing")["status"] == 404


def test_requests_are_answered_once(adapter):
    """The page may send the same request twice (e.g. a retry); it must not be saved twice."""
    import streamlit as st

    from app.dashboard.component import answer_requests

    st.session_state.clear() if hasattr(st.session_state, "clear") else None
    preset = ok(adapter.handle("/api/model"))["presets"]["healthy"]
    before = ok(adapter.handle("/api/stats"))["total"]
    message = {"requests": [{"id": "a1", "path": "/api/predict", "method": "POST", "body": preset}]}
    first = answer_requests(adapter, message)
    second = answer_requests(adapter, message)          # same request again
    assert first == second and first["a1"]["ok"]
    assert ok(adapter.handle("/api/stats"))["total"] == before + 1


def test_app_starts():
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=90).run()
    assert not at.exception


def test_cash_runway():
    from datetime import date

    from app.services.recommendations import cash_runway

    today = date(2026, 12, 17)
    assert cash_runway(None, 100) is None and cash_runway(100, None) is None
    r = cash_runway(12_000_000, 2_000_000, today)
    assert r["months"] == 6.0 and r["status"] == "Medium" and r["out_of_cash"] == "June 2027"
    assert "about 6 months" in r["message"]
    assert cash_runway(1_000, 500, today)["status"] == "High"
    assert cash_runway(0, 500, today)["months"] == 0.0
    assert cash_runway(5_000, 0, today)["months"] is None
    assert cash_runway(30_000, 1_000, today)["status"] == "Low"


def test_predict_with_cash_runway(adapter):
    presets = ok(adapter.handle("/api/model"))["presets"]
    body = {**presets["distressed"], "cash": "6,000,000", "monthly_loss": "3000000"}
    res = ok(adapter.handle("/api/predict?save=false", "POST", body))
    assert res["risk_level"] == "High" and res["runway"]["months"] == 2.0 and res["runway"]["status"] == "High"
    assert ok(adapter.handle("/api/predict?save=false", "POST", presets["healthy"]))["runway"] is None
    bad = adapter.handle("/api/predict?save=false", "POST", {**body, "cash": "-5"})
    assert not bad["ok"] and bad["status"] == 422
    assert 'name="cash"' in (FRONTEND / "index.html").read_text(encoding="utf-8")
