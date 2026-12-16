"""Load the trained model and produce risk predictions with explanations."""

from __future__ import annotations

import json
from functools import lru_cache

import joblib
import pandas as pd

from app.services.recommendations import build_recommendations
from app.utils.config import project_path
from app.utils.financials import FEATURE_LABELS, RAW_FIELDS, compute_ratios, to_model_frame


class ModelNotTrainedError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def load_bundle() -> dict:
    path = project_path("model")
    if not path.exists():
        raise ModelNotTrainedError("No trained model found. Run `python train_model.py` first.")
    return joblib.load(path)


def load_metrics() -> dict:
    path = project_path("metrics")
    if not path.exists():
        raise ModelNotTrainedError("No metrics found. Run `python train_model.py` first.")
    return json.loads(path.read_text(encoding="utf-8"))


def reload() -> None:
    load_bundle.cache_clear()


def risk_level(prob: float, thresholds: dict) -> str:
    if prob >= thresholds["high"]:
        return "High"
    if prob >= thresholds["medium"]:
        return "Medium"
    return "Low"


def _explain(model, row: pd.DataFrame, base_prob: float, reference: dict) -> list[dict]:
    """Contribution of each feature = how much the risk drops if that one feature
    were set to the value of a typical healthy business."""
    variants = pd.concat([row] * len(row.columns), ignore_index=True)
    for i, col in enumerate(row.columns):
        variants.iat[i, i] = reference[col]
    probs = model.predict_proba(variants)[:, 1]
    contributions = [
        {
            "feature": col,
            "label": FEATURE_LABELS[col],
            "impact": round(float(base_prob - p), 4),
        }
        for col, p in zip(row.columns, probs)
    ]
    contributions.sort(key=lambda c: abs(c["impact"]), reverse=True)
    return contributions


def predict_frame(df: pd.DataFrame, explain: bool = True) -> list[dict]:
    """Predict risk for every row of a DataFrame that has the raw fields."""
    bundle = load_bundle()
    model = bundle["model"]
    X = to_model_frame(df[RAW_FIELDS])
    probs = model.predict_proba(X)[:, 1]
    ratios = compute_ratios(df[RAW_FIELDS])

    results = []
    for i, prob in enumerate(probs):
        prob = float(prob)
        level = risk_level(prob, bundle["thresholds"])
        indicators = {k: float(v) for k, v in ratios.iloc[i].items()}
        result = {
            "probability": round(prob, 4),
            "risk_level": level,
            "health_score": round((1 - prob) * 100, 1),
            "indicators": {k: round(v, 4) for k, v in indicators.items()},
            "recommendations": build_recommendations(level, indicators, bundle["benchmarks"]),
        }
        if explain:
            result["contributions"] = _explain(
                model, X.iloc[[i]].reset_index(drop=True), prob, bundle["healthy_reference"]
            )
        results.append(result)
    return results


def predict_one(record: dict, explain: bool = True) -> dict:
    df = pd.DataFrame([{k: float(record[k]) for k in RAW_FIELDS}])
    out = predict_frame(df, explain=explain)[0]
    out["benchmarks"] = load_bundle()["benchmarks"]
    return out


def model_summary() -> dict:
    bundle = load_bundle()
    return {
        "model_name": bundle["model_name"],
        "trained_at": bundle["trained_at"],
        "synthetic": bundle["synthetic"],
        "thresholds": bundle["thresholds"],
        "benchmarks": bundle["benchmarks"],
    }


def is_ready() -> bool:
    try:
        load_bundle()
        return True
    except ModelNotTrainedError:
        return False


__all__ = [
    "ModelNotTrainedError",
    "load_metrics",
    "model_summary",
    "predict_frame",
    "predict_one",
    "is_ready",
    "reload",
]
