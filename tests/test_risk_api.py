"""Tests for the backend: the REST API (app/risk_api.py), its database (app/database.py)
and the client the dashboard uses (app/client.py)."""

import importlib
import os
import socket
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def db_url(tmp_path_factory):
    """Every test module run gets its own empty SQLite database."""
    url = f"sqlite:///{(tmp_path_factory.mktemp('db') / 'test.db').as_posix()}"
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    yield url
    if old is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = old


@pytest.fixture(scope="module")
def api(db_url):
    import app.risk_api as risk_api
    with TestClient(risk_api.app) as client:  # runs start-up: loads the model, connects the database
        client.delete("/v1/assessments", params={"confirm": True})
        yield client


@pytest.fixture(scope="module")
def examples(api):
    return api.get("/v1/examples").json()


# ----------------------------------------------------------------------- service
def test_health_reports_every_part(api):
    body = api.get("/health").json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True and body["model_version"] == "finsight-lr4-1.1"
    assert body["database"] == {"connected": True, "type": "sqlite"}


def test_model_info(api):
    info = api.get("/v1/model").json()
    assert info["thresholds"] == {"medium": 0.2, "high": 0.71}
    assert [i["key"] for i in info["inputs"]] == [
        "net_income_to_assets", "debt_ratio", "cash_flow_to_assets", "asset_turnover"]


# -------------------------------------------------------------------- assessments
def test_assess_one_and_save(api, examples):
    body = {"business_name": "Test Ltd", "sector": "Retail", "period": "FY2025",
            **examples["Typical company that went bankrupt"]}
    out = api.post("/v1/assess", json=body).json()
    assert out["business_name"] == "Test Ltd" and out["risk_level"] == "High"
    assert out["sector"] == "Retail" and out["period"] == "FY2025"
    assert out["warning_signs"] and len(out["ratios"]) == 4
    assert isinstance(out["id"], int)

    saved = api.get(f"/v1/assessments/{out['id']}").json()
    assert saved["business_name"] == "Test Ltd"
    assert saved["sector"] == "Retail" and saved["period"] == "FY2025"
    assert saved["health_score"] == pytest.approx((1 - out["risk_score"]) * 100, abs=0.1)
    assert saved["created_at"].endswith("+00:00")
    assert saved["risk_level"] == "High"
    assert saved["ratios"]["debt_ratio"] == pytest.approx(body["debt_ratio"])
    assert saved["warning_signs"] == out["warning_signs"]


def test_assess_without_saving(api, examples):
    before = api.get("/v1/stats").json()["total_assessments"]
    out = api.post("/v1/assess?save=false", json=examples["Typical healthy company"]).json()
    assert out["id"] is None and out["risk_level"] == "Low"
    assert api.get("/v1/stats").json()["total_assessments"] == before


@pytest.mark.parametrize("body", [
    {"debt_ratio": 0.1},
    {"net_income_to_assets": "abc", "debt_ratio": 0.1, "cash_flow_to_assets": 0.6, "asset_turnover": 0.1},
])
def test_assess_rejects_bad_input(api, body):
    assert api.post("/v1/assess", json=body).status_code == 422


def test_batch_json_is_saved(api, examples):
    businesses = [{"business_name": n, **v} for n, v in examples.items()]
    out = api.post("/v1/assess/batch", json={"businesses": businesses}).json()
    assert out["count"] == 3
    assert out["levels"] == {"Low": 1, "Medium": 1, "High": 1}
    assert all(isinstance(r["id"], int) for r in out["results"])


def test_csv_upload_json_and_csv(api):
    template = api.get("/v1/template.csv").text
    files = {"file": ("businesses.csv", template, "text/csv")}
    out = api.post("/v1/assess/csv", files=files).json()
    assert [r["risk_level"] for r in out["results"]] == ["Low", "Medium", "High"]

    r = api.post("/v1/assess/csv?output=csv&save=false", files=files)
    assert r.headers["content-type"].startswith("text/csv")
    assert "risk_level" in r.text.splitlines()[0]


def test_csv_upload_errors(api):
    assert api.post("/v1/assess/csv", files={"file": ("x.txt", "a,b\n1,2", "text/plain")}).status_code == 400
    bad = "business_name,debt_ratio\nA,0.1\n"
    assert api.post("/v1/assess/csv", files={"file": ("x.csv", bad, "text/csv")}).status_code == 422


# ------------------------------------------------------------------- history (DB)
def test_history_list_filter_search_stats(api):
    everything = api.get("/v1/assessments").json()
    assert everything["total"] == 7            # 1 single + 3 batch + 3 csv saved above
    ids = [i["id"] for i in everything["items"]]
    assert ids == sorted(ids, reverse=True)    # newest first

    high = api.get("/v1/assessments", params={"risk_level": "High"}).json()
    assert high["total"] == 3 and all(i["risk_level"] == "High" for i in high["items"])
    assert api.get("/v1/assessments", params={"search": "test ltd"}).json()["total"] == 1
    assert api.get("/v1/assessments", params={"search": "retail"}).json()["total"] == 1   # sector search
    assert api.get("/v1/assessments", params={"limit": 2}).json()["items"].__len__() == 2

    stats = api.get("/v1/stats").json()
    assert stats["total_assessments"] == 7
    assert stats["by_level"] == {"Low": 2, "Medium": 2, "High": 3}
    assert 0 <= stats["average_health_score"] <= 100
    assert len(stats["trend"]) == 1 and stats["trend"][0]["count"] == 7      # all made today
    assert {s["sector"] for s in stats["sectors"]} == {"Retail", "Not specified"}
    assert len(stats["recent"]) == 6 and stats["recent"][0]["id"] == ids[0]


def test_delete_and_clear(api):
    first = api.get("/v1/assessments", params={"limit": 1}).json()["items"][0]["id"]
    assert api.delete(f"/v1/assessments/{first}").json() == {"deleted": first}
    assert api.get(f"/v1/assessments/{first}").status_code == 404
    assert api.delete(f"/v1/assessments/{first}").status_code == 404
    assert api.delete("/v1/assessments").status_code == 400     # needs confirm=true
    assert api.delete("/v1/assessments", params={"confirm": True}).json() == {"deleted": 6}
    assert api.get("/v1/stats").json()["total_assessments"] == 0


# ------------------------------------------------------------------------ security
def test_api_key(monkeypatch, db_url):
    import app.risk_api as risk_api
    monkeypatch.setenv("FINSIGHT_API_KEY", "secret-123")
    module = importlib.reload(risk_api)
    try:
        with TestClient(module.app) as client:
            assert client.get("/health").status_code == 200           # health stays open
            assert client.get("/v1/model").status_code == 401
            assert client.get("/v1/model", headers={"X-API-Key": "wrong"}).status_code == 401
            assert client.get("/v1/model", headers={"X-API-Key": "secret-123"}).status_code == 200
    finally:
        monkeypatch.delenv("FINSIGHT_API_KEY")
        importlib.reload(risk_api)


# ------------------------------------------------- client <-> real server over HTTP
@pytest.fixture(scope="module")
def live_server(db_url):
    """Start the API with uvicorn on a free port, like in production."""
    import app.risk_api as risk_api
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(risk_api.app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 60
    while not server.started and time.time() < deadline:
        time.sleep(0.1)
    assert server.started, "API did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_client_talks_to_backend(live_server):
    from app.client import ApiError, FinSightClient

    api = FinSightClient(base_url=live_server)
    assert api.health()["database"]["connected"] is True
    examples = api.examples()
    report = api.assess({"business_name": "Client Ltd", **examples["Typical company that went bankrupt"]})
    assert report["risk_level"] == "High" and report["id"]
    assert api.assessment(report["id"])["business_name"] == "Client Ltd"
    assert api.assessments(search="client")["total"] == 1
    assert api.stats()["by_level"]["High"] >= 1
    csv_result = api.assess_csv(api.template_csv().encode(), save=False)
    assert csv_result["levels"]["Low"] == 1

    with pytest.raises(ApiError) as err:
        api.assess({"debt_ratio": 0.1})
    assert err.value.status == 422 and "net_income_to_assets" in str(err.value)

    with pytest.raises(ApiError) as err:
        FinSightClient(base_url="http://127.0.0.1:1", timeout=2).health()
    assert err.value.status == 0 and "Cannot reach" in str(err.value)


def test_old_database_gets_new_columns(tmp_path):
    """A database made before sector/period existed is upgraded when the API starts."""
    import sqlite3

    from app.database import Database

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE assessments (id INTEGER PRIMARY KEY, created_at DATETIME, business_name VARCHAR(120), "
                "source VARCHAR(10), net_income_to_assets FLOAT, debt_ratio FLOAT, cash_flow_to_assets FLOAT, "
                "asset_turnover FLOAT, risk_score FLOAT, risk_level VARCHAR(10), warning_signs TEXT, model_version VARCHAR(40))")
    con.commit()
    con.close()
    db = Database(f"sqlite:///{path.as_posix()}")
    db.init()
    new_id = db.save([{"business_name": "Old Co", "sector": "Retail", "net_income_to_assets": 0.8, "debt_ratio": 0.1,
                       "cash_flow_to_assets": 0.6, "asset_turnover": 0.1, "risk_score": 0.1, "risk_level": "Low",
                       "warning_signs": []}], "single", "test")[0]
    assert db.get(new_id)["sector"] == "Retail"
    db.engine.dispose()


def test_client_embedded_mode(db_url, monkeypatch):
    """Without FINSIGHT_API_URL the client runs the backend in-process: same API, same database."""
    from app.client import FinSightClient

    monkeypatch.delenv("FINSIGHT_API_URL", raising=False)
    api = FinSightClient()
    assert api.mode == "embedded"
    assert api.health()["database"]["connected"] is True
    report = api.assess({"business_name": "Embedded Ltd", **api.examples()["Typical healthy company"]})
    assert report["risk_level"] == "Low" and report["id"]
    assert api.assessments(search="embedded")["total"] == 1
