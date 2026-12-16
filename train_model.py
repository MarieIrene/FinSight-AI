"""Training entry point for the FinSight AI financial distress model.

Usage:
    python train_model.py

Data source
-----------
* If a CSV in ``data/raw/`` contains the six raw indicators plus a binary target
  column (``distressed``, ``bankrupt`` or ``failed``), that real dataset is used.
* Otherwise a synthetic, clearly-labelled demo dataset is generated so the
  system works end to end. Replace it with a real dataset before drawing any
  business conclusions.

Outputs:
    data/processed/training_data.csv
    artifacts/models/finsight_model.joblib
    artifacts/metrics/metrics.json
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.utils.config import PROJECT_ROOT, load_config, project_path
from app.utils.financials import (
    FEATURE_LABELS,
    MODEL_FEATURES,
    RAW_FIELDS,
    compute_ratios,
    normalise_columns,
    to_model_frame,
)

TARGET_ALIASES = ("distressed", "bankrupt", "bankruptcy", "failed", "target")
SECTORS = ["Retail", "Manufacturing", "Agriculture", "Services", "Technology", "Hospitality"]


# --------------------------------------------------------------------------- data
def generate_synthetic_data(n: int, seed: int) -> pd.DataFrame:
    """Simulate small/medium businesses with a latent financial health factor."""
    rng = np.random.default_rng(seed)
    health = rng.normal(0, 1, n)

    total_assets = np.exp(rng.normal(np.log(400_000), 1.3, n))
    turnover = np.exp(rng.normal(np.log(1.1), 0.45, n) + 0.08 * health)
    revenue = total_assets * turnover

    expense_ratio = np.clip(0.86 - 0.10 * health + rng.normal(0, 0.07, n), 0.35, 2.2)
    operating_expenses = revenue * expense_ratio

    debt_ratio = np.clip(0.48 - 0.16 * health + rng.normal(0, 0.12, n), 0.0, 1.6)
    total_debt = total_assets * debt_ratio

    interest = total_debt * rng.uniform(0.05, 0.12, n)
    net_profit = revenue - operating_expenses - interest + rng.normal(0, 0.02, n) * revenue

    depreciation = total_assets * rng.uniform(0.02, 0.07, n)
    working_capital_swing = rng.normal(0, 0.06, n) * revenue
    cash_flow = net_profit + depreciation + working_capital_swing

    df = pd.DataFrame(
        {
            "business_name": [f"Business {i + 1:05d}" for i in range(n)],
            "sector": rng.choice(SECTORS, n),
            "annual_revenue": revenue.round(2),
            "operating_expenses": operating_expenses.round(2),
            "total_debt": total_debt.round(2),
            "total_assets": total_assets.round(2),
            "cash_flow": cash_flow.round(2),
            "net_profit": net_profit.round(2),
        }
    )

    r = compute_ratios(df)
    logit = (
        -1.15
        + 4.0 * (r.debt_to_asset_ratio - 0.5)
        - 9.0 * r.roa
        - 1.2 * np.clip(r.cash_flow_to_debt, -1, 1.5)
        + 3.0 * (r.expense_ratio - 0.9)
        + rng.normal(0, 0.6, n)
    )
    prob = 1 / (1 + np.exp(-logit))
    df["distressed"] = (rng.uniform(0, 1, n) < prob).astype(int)
    df["data_source"] = "synthetic"
    return df


def load_real_dataset() -> pd.DataFrame | None:
    raw_dir = project_path("raw_data_dir")
    for csv in sorted(raw_dir.glob("*.csv")):
        df = normalise_columns(pd.read_csv(csv))
        target = next((c for c in df.columns if str(c).lower() in TARGET_ALIASES), None)
        if target and all(f in df.columns for f in RAW_FIELDS):
            df = df.rename(columns={target: "distressed"})
            df = df.dropna(subset=RAW_FIELDS + ["distressed"])
            df = df[df.total_assets > 0]
            df["distressed"] = df["distressed"].astype(int)
            df["data_source"] = csv.name
            print(f"Using real dataset: {csv.relative_to(PROJECT_ROOT)} ({len(df)} rows)")
            return df
    return None


# ------------------------------------------------------------------------ training
def build_candidates(seed: int) -> dict[str, Pipeline]:
    return {
        "Logistic Regression": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))]
        ),
        "Random Forest": Pipeline(
            [
                (
                    "clf",
                    RandomForestClassifier(
                        n_estimators=300, min_samples_leaf=4, class_weight="balanced",
                        random_state=seed, n_jobs=-1,
                    ),
                )
            ]
        ),
        "Gradient Boosting": Pipeline(
            [("clf", GradientBoostingClassifier(random_state=seed, n_estimators=250, max_depth=3))]
        ),
    }


def risk_level(prob: float, thresholds: dict) -> str:
    if prob >= thresholds["high"]:
        return "High"
    if prob >= thresholds["medium"]:
        return "Medium"
    return "Low"


def main() -> None:
    cfg = load_config()
    seed = cfg["random_state"]

    df = load_real_dataset()
    if df is None:
        print("No labelled dataset found in data/raw/ - generating synthetic demo data.")
        df = generate_synthetic_data(cfg["synthetic_samples"], seed)

    processed_path = project_path("processed_data")
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    compute_ratios(df).to_csv(processed_path, index=False)

    X = to_model_frame(df)
    y = df["distressed"].to_numpy()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=cfg["test_size"], stratify=y, random_state=seed
    )

    print("Comparing models (5-fold ROC AUC on training split):")
    comparison = {}
    for name, pipe in build_candidates(seed).items():
        scores = cross_val_score(pipe, X_train, y_train, cv=5, scoring="roc_auc", n_jobs=-1)
        comparison[name] = round(float(scores.mean()), 4)
        print(f"  {name:<20} {scores.mean():.4f} +/- {scores.std():.4f}")

    best_name = max(comparison, key=comparison.get)
    model = build_candidates(seed)[best_name].fit(X_train, y_train)
    print(f"Selected: {best_name}")

    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    thresholds = cfg["risk_thresholds"]
    levels = pd.Series([risk_level(p, thresholds) for p in proba])

    perm = permutation_importance(
        model, X_test, y_test, scoring="roc_auc", n_repeats=8, random_state=seed, n_jobs=-1
    )
    importance = sorted(
        (
            {"feature": f, "label": FEATURE_LABELS[f], "importance": round(float(v), 4)}
            for f, v in zip(MODEL_FEATURES, perm.importances_mean)
        ),
        key=lambda d: d["importance"],
        reverse=True,
    )

    fpr, tpr, _ = roc_curve(y_test, proba)
    idx = np.linspace(0, len(fpr) - 1, min(40, len(fpr))).astype(int)

    healthy = df[df.distressed == 0]
    healthy_ratios = compute_ratios(healthy)
    benchmarks = {
        col: round(float(healthy_ratios[col].median()), 4)
        for col in ["debt_to_asset_ratio", "roa", "expense_ratio", "profit_margin",
                    "cash_flow_to_debt", "asset_turnover"]
    }

    metrics = {
        "model_name": best_name,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_source": str(df["data_source"].iloc[0]),
        "synthetic": bool(df["data_source"].iloc[0] == "synthetic"),
        "n_samples": int(len(df)),
        "n_train": int(len(X_train)),
        "n_test": int(len(X_test)),
        "distress_rate": round(float(y.mean()), 4),
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "precision": round(float(precision_score(y_test, pred)), 4),
        "recall": round(float(recall_score(y_test, pred)), 4),
        "f1": round(float(f1_score(y_test, pred)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "roc_curve": {"fpr": fpr[idx].round(4).tolist(), "tpr": tpr[idx].round(4).tolist()},
        "model_comparison": comparison,
        "feature_importance": importance,
        "risk_thresholds": thresholds,
        "test_risk_distribution": {lvl: int((levels == lvl).sum()) for lvl in ["Low", "Medium", "High"]},
        "healthy_benchmarks": benchmarks,
    }

    bundle = {
        "model": model,
        "features": MODEL_FEATURES,
        "model_name": best_name,
        # Reference point for explanations: the typical healthy business.
        "healthy_reference": to_model_frame(healthy).median().to_dict(),
        "benchmarks": benchmarks,
        "thresholds": thresholds,
        "trained_at": metrics["trained_at"],
        "synthetic": metrics["synthetic"],
    }

    model_path = project_path("model")
    metrics_path = project_path("metrics")
    model_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, model_path)
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print(
        f"Test accuracy {metrics['accuracy']:.3f} | ROC AUC {metrics['roc_auc']:.3f} | "
        f"recall {metrics['recall']:.3f}"
    )
    print(f"Saved model   -> {model_path.relative_to(PROJECT_ROOT)}")
    print(f"Saved metrics -> {metrics_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
