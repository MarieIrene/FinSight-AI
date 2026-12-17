"""Tests for the FinSight early-warning model (app/services/risk_model.py)."""

import pandas as pd
import pytest

from app.services.risk_model import FEATURES, InputError, RiskModel, train


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    # Train into a temporary folder so the tests never touch the real artifacts.
    path = tmp_path_factory.mktemp("model") / "model.joblib"
    return RiskModel.load(path)


def test_scores_match_the_notebook(model):
    cv = model.bundle["metrics"]["cross_validation"]
    assert cv["roc_auc"]["mean"] == pytest.approx(0.931, abs=0.002)
    assert cv["pr_auc"]["mean"] == pytest.approx(0.380, abs=0.002)
    assert model.thresholds == {"medium": 0.20, "high": 0.71}


def test_examples_get_the_expected_level(model):
    examples = model.bundle["examples"]
    assert model.assess(examples["Typical healthy company"])["risk_level"] == "Low"
    assert model.assess(examples["Company to watch (medium risk)"])["risk_level"] == "Medium"
    assert model.assess(examples["Typical company that went bankrupt"])["risk_level"] == "High"


def test_assess_report_shape(model):
    report = model.assess(model.bundle["examples"]["Typical company that went bankrupt"])
    assert set(report) >= {"risk_level", "risk_score", "warning_signs", "advice", "ratios",
                           "out_of_range", "model_version", "disclaimer"}
    assert 0 <= report["risk_score"] <= 1
    assert len(report["ratios"]) == 4
    assert report["warning_signs"], "a bankrupt example should have at least one warning sign"
    assert len(report["advice"]) == len(report["warning_signs"])


def test_more_debt_means_more_risk(model):
    base = dict(model.bundle["examples"]["Typical healthy company"])
    more_debt = {**base, "debt_ratio": base["debt_ratio"] + 0.05}
    assert model.assess(more_debt)["risk_score"] > model.assess(base)["risk_score"]


def test_accepts_dataset_column_names(model):
    record = model.bundle["examples"]["Typical healthy company"]
    as_dataset = {FEATURES[k]: v for k, v in record.items()}
    assert model.assess(as_dataset)["risk_score"] == model.assess(record)["risk_score"]


def test_batch_predict(model):
    df = model.template()
    out = model.predict(df)
    assert list(out["risk_level"]) == ["Low", "Medium", "High"]
    assert {"risk_score", "risk_level", "warning_signs", "out_of_range"} <= set(out.columns)
    assert list(out["business_name"]) == list(df["business_name"])


def test_out_of_range_is_flagged(model):
    record = {**model.bundle["examples"]["Typical healthy company"], "debt_ratio": 5.0}
    assert model.assess(record)["out_of_range"] == ["debt_ratio"]


@pytest.mark.parametrize("bad", [
    {"debt_ratio": 0.1},  # missing ratios
    {"net_income_to_assets": "abc", "debt_ratio": 0.1, "cash_flow_to_assets": 0.6, "asset_turnover": 0.1},
    {"net_income_to_assets": None, "debt_ratio": 0.1, "cash_flow_to_assets": 0.6, "asset_turnover": 0.1},
])
def test_bad_input_raises(model, bad):
    with pytest.raises(InputError):
        model.assess(bad)


def test_reload_uses_saved_file(model, tmp_path):
    path = tmp_path / "m.joblib"
    first = RiskModel.load(path)
    second = RiskModel.load(path, retrain_if_needed=False)
    assert first.bundle["trained_at"] == second.bundle["trained_at"]


def test_model_comparison_in_info(model):
    comparison = model.info()["model_comparison"]
    chosen = [m for m in comparison if m["chosen"]]
    assert len(chosen) == 1 and chosen[0]["inputs"] == 4


def test_report_has_recommendations_and_impacts(model):
    high = model.assess(model.bundle["examples"]["Typical company that went bankrupt"])
    rec = high["recommendations"]
    assert rec["headline"].startswith("High risk")
    assert "cannot predict an exact failure date" in rec["timing"]                        # no false promise of a date
    titles = [a["title"] for a in rec["actions"]]
    assert titles[0].startswith("This week") and len(titles) == 6          # ordered rescue plan
    assert rec["actions"][0]["priority"] == "Critical"
    assert {a["key"] for a in rec["alerts"]} == {r["key"] for r in high["ratios"] if r["is_warning"]}
    assert high["ratios"][0]["impact"] > 0                                 # biggest driver raises the risk

    low = model.assess(model.bundle["examples"]["Typical healthy company"])
    assert low["recommendations"]["headline"] == "Your business is financially healthy"
    assert all(abs(r["impact"]) < 0.2 for r in low["ratios"])
