"""FinSight AI risk model: train, save, load and use the business failure early-warning model.

This is the interface the dashboard uses. Typical use::

    from app.services.risk_model import RiskModel

    model = RiskModel.load()            # loads the saved model, or trains it if missing/outdated
    report = model.assess({
        "net_income_to_assets": 0.78,
        "debt_ratio": 0.20,
        "cash_flow_to_assets": 0.63,
        "asset_turnover": 0.03,
    })
    report["risk_level"]                # "Low" | "Medium" | "High"

The model is the improved logistic regression from ``notebooks/FinSight_model.ipynb``:
4 financial ratios, risk levels set from out-of-fold predictions, and a plain-language
reason for every warning. Inputs use the same scale as the training data (the Taiwanese
bankruptcy dataset, where the ratios are published on a 0-1 scale).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, make_scorer, roc_auc_score, roc_curve
from sklearn.model_selection import (
    RepeatedStratifiedKFold,
    StratifiedKFold,
    cross_val_predict,
    cross_validate,
    train_test_split,
)
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from app.services.recommendations import build_recommendations

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "data" / "processed" / "data_clean.csv"
MODEL_PATH = PROJECT_ROOT / "artifacts" / "models" / "finsight_improved_model.joblib"
METRICS_PATH = PROJECT_ROOT / "artifacts" / "metrics" / "finsight_improved_metrics.json"

MODEL_VERSION = "finsight-lr4-1.2"
TARGET = "Bankrupt?"
SEED = 42
TEST_SIZE = 0.2
TARGET_RECALL = 0.95     # Medium + High must catch at least this share of failures (out-of-fold)
TARGET_PRECISION = 0.25  # at least this share of "High" companies really failed (out-of-fold)
WARNING_PUSH = 0.25      # a ratio counts as a warning sign when it pushes the risk up by more than this
LEVELS = ("Low", "Medium", "High")

# Model inputs, in order: short key -> column name in the dataset
FEATURES: dict[str, str] = {
    "net_income_to_assets": "Net Income to Total Assets",
    "debt_ratio": "Debt ratio %",
    "cash_flow_to_assets": "Cash Flow to Total Assets",
    "asset_turnover": "Total Asset Turnover",
}
LABELS = {
    "net_income_to_assets": "Net income / total assets",
    "debt_ratio": "Debt ratio",
    "cash_flow_to_assets": "Cash flow / total assets",
    "asset_turnover": "Revenue / total assets",
}
MEANING = {
    "net_income_to_assets": "Profit left after all costs and interest, compared with what the business owns.",
    "debt_ratio": "Share of what the business owns that is paid for with debt.",
    "cash_flow_to_assets": "Cash the business generates, compared with what it owns.",
    "asset_turnover": "Sales, compared with what the business owns.",
}
WARNING_TEXT = {
    "net_income_to_assets": "Profit after interest is low for the size of the business",
    "debt_ratio": "Debt is high compared with what the business owns",
    "cash_flow_to_assets": "Little cash is coming in compared with what the business owns",
    "asset_turnover": "Sales are low compared with what the business owns",
}
ADVICE = {
    "net_income_to_assets": "Review prices and the biggest costs; check how much profit goes to interest.",
    "debt_ratio": "Avoid new borrowing; plan to repay or restructure the most expensive debt first.",
    "cash_flow_to_assets": "Speed up collection from customers and keep a cash reserve for bills.",
    "asset_turnover": "Look for ways to grow sales, or sell assets that are not producing revenue.",
}
DISCLAIMER = (
    "The risk level compares these accounts with companies that went bankrupt. "
    "It is an early warning, not a forecast that the business will fail within a set time. "
    "The risk score is a ranking (higher = riskier), not a real-world probability."
)


# Cross-validation results from notebooks/FinSight_baseline_model.ipynb (steps 11-16) and
# notebooks/FinSight_model.ipynb: same training data, same 15 runs, for the "Model Insights" page.
MODEL_COMPARISON = [
    {"model": "Logistic regression (chosen)", "inputs": 4, "roc_auc": 0.931, "pr_auc": 0.380, "recall_at_15pct": 0.858, "chosen": True},
    {"model": "Logistic regression (baseline)", "inputs": 6, "roc_auc": 0.927, "pr_auc": 0.366, "recall_at_15pct": 0.837, "chosen": False},
    {"model": "Random forest", "inputs": 6, "roc_auc": 0.920, "pr_auc": 0.335, "recall_at_15pct": 0.822, "chosen": False},
    {"model": "Gradient boosting", "inputs": 6, "roc_auc": 0.917, "pr_auc": 0.334, "recall_at_15pct": 0.803, "chosen": False},
    {"model": "SVM", "inputs": 6, "roc_auc": 0.902, "pr_auc": 0.253, "recall_at_15pct": 0.765, "chosen": False},
    {"model": "Random forest (all columns)", "inputs": 79, "roc_auc": 0.939, "pr_auc": 0.417, "recall_at_15pct": 0.868, "chosen": False},
]


class InputError(ValueError):
    """Raised when the input cannot be scored (missing or non-numeric ratios)."""


# ------------------------------------------------------------------------- training
def _recall_at_budget(y_true, score, budget=0.15):
    n_flag = int(np.ceil(budget * len(score)))
    riskiest = np.argsort(-np.asarray(score))[:n_flag]
    return np.asarray(y_true)[riskiest].sum() / np.sum(y_true)


def _new_pipeline() -> Pipeline:
    return make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=5000))


def _level(score: float, thresholds: Mapping[str, float]) -> str:
    if score >= thresholds["high"]:
        return "High"
    if score >= thresholds["medium"]:
        return "Medium"
    return "Low"


def train(data_path: Path | str = DATA_PATH) -> dict[str, Any]:
    """Train the model exactly as in ``notebooks/FinSight_model.ipynb`` and return the bundle."""
    df = pd.read_csv(data_path)
    X = df[list(FEATURES.values())].rename(columns={v: k for k, v in FEATURES.items()})
    y = df[TARGET].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=SEED
    )

    # 1. Cross-validated scores (training data only, 5 folds x 3 repeats)
    cv = cross_validate(
        _new_pipeline(), X_train, y_train,
        cv=RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED),
        scoring={"roc_auc": "roc_auc", "pr_auc": "average_precision",
                 "recall_at_15pct": make_scorer(_recall_at_budget, response_method="predict_proba")},
    )
    cv_scores = {k: {"mean": round(float(cv[f"test_{k}"].mean()), 4), "std": round(float(cv[f"test_{k}"].std()), 4)}
                 for k in ("roc_auc", "pr_auc", "recall_at_15pct")}

    # 2. Risk-level cut-offs from out-of-fold predictions
    oof = cross_val_predict(_new_pipeline(), X_train, y_train,
                            cv=StratifiedKFold(5, shuffle=True, random_state=SEED),
                            method="predict_proba")[:, 1]
    grid = np.round(np.arange(0.05, 0.96, 0.01), 2)
    recall = np.array([y_train[oof >= t].sum() / y_train.sum() for t in grid])
    precision = np.array([y_train[oof >= t].mean() if (oof >= t).any() else 0.0 for t in grid])
    thresholds = {"medium": float(grid[recall >= TARGET_RECALL].max()),
                  "high": float(grid[precision >= TARGET_PRECISION].min())}

    # 3. Final model and a one-time check on the hidden test companies
    model = _new_pipeline().fit(X_train, y_train)
    score = model.predict_proba(X_test)[:, 1]
    levels = pd.Series([_level(s, thresholds) for s in score], index=y_test.index)
    alert = (levels != "Low").astype(int)
    tn, fp, fn, tp = confusion_matrix(y_test, alert).ravel()
    fpr, tpr, _ = roc_curve(y_test, score)
    keep = np.unique(np.linspace(0, len(fpr) - 1, min(len(fpr), 80)).round().astype(int))  # enough points to draw
    test_metrics = {
        "companies": int(len(y_test)),
        "bankrupt": int(y_test.sum()),
        "train_companies": int(len(y_train)),
        "train_bankrupt": int(y_train.sum()),
        "roc_curve": {"fpr": [round(float(v), 4) for v in fpr[keep]], "tpr": [round(float(v), 4) for v in tpr[keep]]},
        "roc_auc": round(float(roc_auc_score(y_test, score)), 4),
        "pr_auc": round(float(average_precision_score(y_test, score)), 4),
        "recall_at_15pct": round(float(_recall_at_budget(y_test, score)), 4),
        "alert_confusion_matrix": {"correct_all_clear": int(tn), "false_alarms": int(fp),
                                   "missed_failures": int(fn), "caught_failures": int(tp)},
        "levels": {lvl: {"companies": int((levels == lvl).sum()),
                         "bankrupt": int(y_test[levels == lvl].sum())} for lvl in LEVELS},
    }

    # 4. Reference values the dashboard can show next to a company's ratios
    healthy = X_train[y_train == 0]
    failed = X_train[y_train == 1]
    reference = {
        key: {"min": float(X_train[key].min()), "max": float(X_train[key].max()),
              "healthy_median": float(healthy[key].median()), "failed_median": float(failed[key].median())}
        for key in FEATURES
    }

    # 5. Example companies from the test data (median score in each group)
    def _median_company(mask) -> dict[str, float]:
        s = pd.Series(score[mask.values], index=X_test.index[mask.values]).sort_values()
        return {k: round(float(v), 6) for k, v in X_test.loc[s.index[len(s) // 2]].items()}

    examples = {
        "Typical healthy company": _median_company(y_test == 0),
        "Company to watch (medium risk)": _median_company(levels == "Medium"),
        "Typical company that went bankrupt": _median_company(y_test == 1),
    }

    return {
        "model": model,
        "model_version": MODEL_VERSION,
        "sklearn_version": sklearn.__version__,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "features": list(FEATURES),
        "dataset_columns": dict(FEATURES),
        "thresholds": thresholds,
        "weights": {k: round(float(w), 4) for k, w in zip(FEATURES, model[-1].coef_[0])},
        "reference": reference,
        "train_values": {k: np.sort(X_train[k].to_numpy()) for k in FEATURES},  # for percentiles
        "metrics": {"cross_validation": cv_scores, "test": test_metrics},
        "examples": examples,
        "settings": {"seed": SEED, "test_size": TEST_SIZE, "target_recall": TARGET_RECALL,
                     "target_precision": TARGET_PRECISION},
    }


def save(bundle: dict[str, Any], path: Path | str = MODEL_PATH, metrics_path: Path | str = METRICS_PATH) -> None:
    path, metrics_path = Path(path), Path(metrics_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    public = {k: bundle[k] for k in ("model_version", "trained_at", "sklearn_version", "features",
                                     "thresholds", "weights", "reference", "metrics", "settings")}
    metrics_path.write_text(json.dumps(public, indent=2), encoding="utf-8")


# -------------------------------------------------------------------------- using it
class RiskModel:
    """The trained model plus everything needed to explain its answers."""

    def __init__(self, bundle: dict[str, Any]):
        self.bundle = bundle
        self.pipeline: Pipeline = bundle["model"]
        self.features: list[str] = bundle["features"]
        self.thresholds: dict[str, float] = bundle["thresholds"]

    # ---- loading
    @classmethod
    def load(cls, path: Path | str = MODEL_PATH, retrain_if_needed: bool = True) -> "RiskModel":
        """Load the saved model. Trains and saves it first if the file is missing, or if it was
        made by another model version or another scikit-learn version (old files may not load)."""
        path = Path(path)
        bundle = None
        if path.exists():
            try:
                bundle = joblib.load(path)
            except Exception:  # file from an incompatible library version
                bundle = None
            if bundle and (bundle.get("model_version") != MODEL_VERSION
                           or bundle.get("sklearn_version") != sklearn.__version__):
                bundle = None
        if bundle is None:
            if not retrain_if_needed:
                raise FileNotFoundError(f"No usable model at {path}. Run `python train_risk_model.py`.")
            bundle = train()
            save(bundle, path)
        return cls(bundle)

    # ---- inputs
    def _to_frame(self, data: Mapping[str, Any] | pd.DataFrame) -> pd.DataFrame:
        df = pd.DataFrame([dict(data)]) if not isinstance(data, pd.DataFrame) else data.copy()
        df = df.rename(columns={v: k for k, v in FEATURES.items()})  # accept dataset column names too
        missing = [k for k in self.features if k not in df.columns]
        if missing:
            raise InputError(f"Missing ratio(s): {', '.join(missing)}. Expected: {', '.join(self.features)}.")
        out = df[self.features].apply(pd.to_numeric, errors="coerce")
        bad = out.isna() | ~np.isfinite(out)
        if bad.any().any():
            cols = [c for c in self.features if bad[c].any()]
            raise InputError(f"These ratios must be numbers: {', '.join(cols)}.")
        return out.astype(float)

    def _out_of_range(self, row: pd.Series) -> list[str]:
        ref = self.bundle["reference"]
        return [k for k in self.features if not ref[k]["min"] <= row[k] <= ref[k]["max"]]

    def _percentile(self, key: str, value: float) -> float:
        values = self.bundle["train_values"][key]
        return round(100.0 * np.searchsorted(values, value, side="right") / len(values), 1)

    # ---- predictions
    def risk_level(self, score: float) -> str:
        return _level(score, self.thresholds)

    def score(self, data: Mapping[str, Any] | pd.DataFrame) -> np.ndarray:
        """Risk scores (0-1, higher = riskier) for one record or a DataFrame."""
        return self.pipeline.predict_proba(self._to_frame(data))[:, 1]

    def _pushes(self, X: pd.DataFrame) -> np.ndarray:
        """Each ratio's exact push on the risk score (weight x standardised value)."""
        return self.pipeline[-1].coef_[0] * self.pipeline[0].transform(X)

    def assess(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """Full report for one business: level, score, warning signs, advice and per-ratio details."""
        X = self._to_frame(record)
        score = float(self.pipeline.predict_proba(X)[0, 1])
        pushes = self._pushes(X)[0]
        ref = self.bundle["reference"]
        # Impact of each ratio: how much lower the risk score would be if only that ratio were at the
        # level of a typical healthy business (positive = this ratio raises the risk).
        variants = pd.concat([X] * len(self.features), ignore_index=True)
        for i, key in enumerate(self.features):
            variants.loc[i, key] = ref[key]["healthy_median"]
        impacts = score - self.pipeline.predict_proba(variants)[:, 1]
        ratios = []
        for key, push, impact in zip(self.features, pushes, impacts):
            value = float(X.iloc[0][key])
            ratios.append({
                "key": key,
                "label": LABELS[key],
                "meaning": MEANING[key],
                "value": value,
                "healthy_median": ref[key]["healthy_median"],
                "failed_median": ref[key]["failed_median"],
                "percentile": self._percentile(key, value),
                "push": round(float(push), 3),
                "impact": round(float(impact), 4),
                "is_warning": bool(push > WARNING_PUSH),
            })
        ratios.sort(key=lambda r: r["push"], reverse=True)
        warnings_ = [r for r in ratios if r["is_warning"]]
        level = self.risk_level(score)
        return {
            "risk_level": level,
            "risk_score": round(score, 4),
            "warning_signs": [WARNING_TEXT[r["key"]] for r in warnings_],
            "advice": [ADVICE[r["key"]] for r in warnings_],
            "ratios": ratios,
            "recommendations": build_recommendations(level, ratios),
            "out_of_range": self._out_of_range(X.iloc[0]),
            "model_version": self.bundle["model_version"],
            "disclaimer": DISCLAIMER,
        }

    def predict(self, df: pd.DataFrame) -> pd.DataFrame:
        """Score many businesses (e.g. an uploaded CSV). Returns the input plus result columns."""
        X = self._to_frame(df)
        scores = self.pipeline.predict_proba(X)[:, 1]
        pushes = self._pushes(X)
        out = df.copy()
        out["risk_score"] = scores.round(4)
        out["risk_level"] = [self.risk_level(s) for s in scores]
        out["warning_signs"] = [
            "; ".join(WARNING_TEXT[k] for k, p in sorted(zip(self.features, row), key=lambda t: -t[1])
                      if p > WARNING_PUSH)
            for row in pushes
        ]
        out["out_of_range"] = [", ".join(self._out_of_range(X.loc[i])) for i in X.index]
        return out

    # ---- information for the dashboard
    def info(self) -> dict[str, Any]:
        """Everything a 'model' or 'about' page needs: version, inputs, cut-offs, scores, examples."""
        b = self.bundle
        return {
            "model_version": b["model_version"],
            "trained_at": b["trained_at"],
            "model_type": "Logistic regression (4 financial ratios)",
            "inputs": [
                {"key": k, "label": LABELS[k], "meaning": MEANING[k], "dataset_column": FEATURES[k],
                 **b["reference"][k], "weight": b["weights"][k]}
                for k in self.features
            ],
            "thresholds": self.thresholds,
            "metrics": b["metrics"],
            "model_comparison": MODEL_COMPARISON,
            "examples": b["examples"],
            "disclaimer": DISCLAIMER,
        }

    def template(self) -> pd.DataFrame:
        """An example CSV layout for batch uploads (one row per example company)."""
        rows = [{"business_name": name, **values} for name, values in self.bundle["examples"].items()]
        return pd.DataFrame(rows, columns=["business_name", *self.features])


__all__ = ["RiskModel", "InputError", "train", "save", "FEATURES", "LABELS", "LEVELS", "MODEL_PATH"]
