"""API tests for FinSight AI. Run with:  python -m pytest -q

Requires a trained model (python train_model.py). Uses a temporary database.
"""

import pytest
from fastapi.testclient import TestClient

from app.services import model_service
from app.utils import config

pytestmark = pytest.mark.skipif(not model_service.is_ready(), reason="model not trained")

HEALTHY = dict(annual_revenue=850e6, operating_expenses=680e6, total_debt=190e6,
               total_assets=620e6, cash_flow=140e6, net_profit=120e6)
DISTRESSED = dict(annual_revenue=300e6, operating_expenses=352e6, total_debt=540e6,
                  total_assets=560e6, cash_flow=-45e6, net_profit=-88e6)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    original = config.project_path

    def patched(key):
        return tmp_path / "test.db" if key == "database" else original(key)

    monkeypatch.setattr("app.services.storage.project_path", patched)
    from app.main import app
    return TestClient(app)


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "model_ready": True}


def test_frontend_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "FinSight AI" in r.text


def test_healthy_vs_distressed(client):
    low = client.post("/api/predict", json=HEALTHY).json()
    high = client.post("/api/predict", json=DISTRESSED).json()
    assert low["risk_level"] == "Low"
    assert high["risk_level"] == "High"
    assert high["probability"] > low["probability"]
    assert high["recommendations"]["alerts"], "distressed business should get alerts"
    assert len(high["recommendations"]["actions"]) >= 3
    assert high["contributions"][0]["label"]
    assert abs(low["indicators"]["debt_to_asset_ratio"] - 190 / 620) < 1e-3


def test_history_and_stats(client):
    client.post("/api/predict", json={**HEALTHY, "business_name": "A"})
    client.post("/api/predict?save=false", json=HEALTHY)
    rows = client.get("/api/assessments").json()
    assert len(rows) == 1 and rows[0]["business_name"] == "A"
    assert client.get("/api/stats").json()["total"] == 1
    assert client.delete(f"/api/assessments/{rows[0]['id']}").status_code == 200
    assert client.get("/api/assessments").json() == []


def test_validation(client):
    bad = {**HEALTHY, "total_assets": 0}
    assert client.post("/api/predict", json=bad).status_code == 422


def test_batch(client):
    csv = client.get("/api/template.csv").text + "Broken,Retail,1,1,1,0,1,1\n"
    r = client.post("/api/predict/batch", files={"file": ("x.csv", csv, "text/csv")})
    body = r.json()
    assert r.status_code == 200
    assert body["processed"] == 3
    assert len(body["errors"]) == 1
