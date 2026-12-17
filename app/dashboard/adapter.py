"""Answers the dashboard's requests (the /api/... calls in frontend/app.js).

Every answer is built from the FinSight backend through ``app.client.FinSightClient``
(dashboard -> client -> REST API -> model / database). This module only reshapes the API's
answers into the JSON the dashboard page was designed for.
"""

from __future__ import annotations

import io
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from app.client import ApiError, FinSightClient
from app.services.recommendations import ALERT_PUSH, cash_runway
from app.services.risk_model import FEATURES

def _amount(value: Any) -> float | None:
    """An optional money amount from the form: None when empty."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError as exc:
        raise ApiError(422, "Cash and monthly loss must be numbers.") from exc


KEYS = ["net_income_to_assets", "debt_ratio", "cash_flow_to_assets", "asset_turnover"]
BETTER = {"net_income_to_assets": "higher", "debt_ratio": "lower", "cash_flow_to_assets": "higher", "asset_turnover": "higher"}
PRESETS = {  # "Try an example" buttons -> example companies from the model's test data
    "healthy": ("Typical healthy company", "Kigali Fresh Foods Ltd", "Retail"),
    "warning": ("Company to watch (medium risk)", "Umoja Textiles", "Manufacturing"),
    "distressed": ("Typical company that went bankrupt", "Sunrise Lodge", "Hospitality"),
}


def _health(risk_score: float) -> float:
    return round((1 - risk_score) * 100, 1)


class DashboardAdapter:
    def __init__(self, api: FinSightClient):
        self.api = api
        self._model: dict | None = None

    # ------------------------------------------------------------------ dispatch
    def handle(self, path: str, method: str = "GET", body: Any = None) -> dict:
        """Returns {"ok": True, "body": ...} or {"ok": False, "status": ..., "detail": ...}."""
        url = urlsplit(path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        route = url.path.rstrip("/")
        try:
            if method == "GET" and route == "/api/health":
                result = self.health()
            elif method == "GET" and route == "/api/model":
                result = self.model()
            elif method == "GET" and route == "/api/stats":
                result = self.stats()
            elif method == "GET" and route == "/api/template.csv":
                result = {"csv": self.api.template_csv()}
            elif method == "POST" and route == "/api/predict":
                result = self.predict(body or {}, save=query.get("save", "true") != "false")
            elif method == "POST" and route == "/api/predict/batch":
                result = self.batch(body or {}, save=query.get("save", "true") != "false")
            elif method == "GET" and route == "/api/assessments":
                result = self.history(query.get("risk_level") or None, query.get("search") or None)
            elif method == "DELETE" and route == "/api/assessments":
                result = self.api.clear_assessments()
            elif route.startswith("/api/assessments/") and route.rsplit("/", 1)[1].isdigit():
                assessment_id = int(route.rsplit("/", 1)[1])
                result = self.detail(assessment_id) if method == "GET" else self.api.delete_assessment(assessment_id)
            else:
                return {"ok": False, "status": 404, "detail": f"Unknown request: {method} {path}"}
            return {"ok": True, "body": result}
        except ApiError as e:
            return {"ok": False, "status": e.status, "detail": str(e)}
        except (KeyError, TypeError, ValueError) as e:
            return {"ok": False, "status": 400, "detail": f"Bad request: {e}"}

    # ------------------------------------------------------------------ service + model
    def health(self) -> dict:
        h = self.api.health()
        return {"status": h["status"], "model_ready": h["model_loaded"], "model_version": h["model_version"],
                "database_connected": h["database"]["connected"], "database_type": h["database"]["type"],
                "backend": self.api.location}

    def model(self) -> dict:
        if self._model is None:
            info = self.api.model_info()
            test = info["metrics"]["test"]
            # Early warning (Medium or High) on the test companies: how many failures get a warning
            cm = test["alert_confusion_matrix"]
            tn, fp, fn, tp = cm["correct_all_clear"], cm["false_alarms"], cm["missed_failures"], cm["caught_failures"]
            warning_recall = tp / (tp + fn) if tp + fn else 0.0
            # Prediction of failure (High) on the test companies: accuracy, precision, recall, F1
            high, n_test, n_bankrupt = test["levels"]["High"], test["companies"], test["bankrupt"]
            h_tp, h_fp = high["bankrupt"], high["companies"] - high["bankrupt"]
            h_fn = n_bankrupt - h_tp
            h_tn = n_test - h_tp - h_fp - h_fn
            precision = h_tp / (h_tp + h_fp) if h_tp + h_fp else 0.0
            recall_high = h_tp / (h_tp + h_fn) if h_tp + h_fn else 0.0
            examples = info["examples"]
            n_samples = test["companies"] + test["train_companies"]
            self._model = {
                "model_name": "Logistic regression",
                "model_version": info["model_version"],
                "thresholds": info["thresholds"],
                "benchmarks": {i["key"]: i["healthy_median"] for i in info["inputs"]},
                "inputs": [{**i, "better": BETTER[i["key"]]} for i in info["inputs"]],
                "presets": {name: {"business_name": biz, "sector": sector, "period": "FY2025", **examples[example]}
                            for name, (example, biz, sector) in PRESETS.items()},
                "disclaimer": info["disclaimer"],
                "metrics": {
                    "model_name": "Logistic regression (4 ratios)",
                    "trained_at": info["trained_at"],
                    "synthetic": False,
                    "roc_auc": test["roc_auc"],
                    "cv_roc_auc": info["metrics"]["cross_validation"]["roc_auc"]["mean"],
                    "accuracy": (h_tn + h_tp) / n_test,           # High = predicted failure
                    "precision": precision,
                    "recall_high": recall_high,
                    "f1": 2 * precision * recall_high / (precision + recall_high) if precision + recall_high else 0.0,
                    "recall": warning_recall,                     # failures rated Medium or High
                    "caught_high": h_tp,
                    "n_bankrupt_test": n_bankrupt,
                    "confusion_matrix": [[tn, fp], [fn, tp]],
                    "feature_importance": sorted(
                        [{"label": i["label"], "importance": abs(i["weight"])} for i in info["inputs"]],
                        key=lambda f: -f["importance"]),
                    "roc_curve": test["roc_curve"],
                    "model_comparison": {f'{m["model"]} ({m["inputs"]})': m["roc_auc"] for m in info["model_comparison"]},
                    "n_samples": n_samples,
                    "n_train": test["train_companies"],
                    "n_test": test["companies"],
                    "distress_rate": (test["bankrupt"] + test["train_bankrupt"]) / n_samples,
                },
            }
        return self._model

    # ------------------------------------------------------------------ overview
    def stats(self) -> dict:
        s = self.api.stats()
        return {
            "total": s["total_assessments"],
            "average_health_score": s["average_health_score"],
            "distribution": s["by_level"],
            "trend": [{"date": t["date"], "avg_score": t["average_health_score"], "count": t["count"]} for t in s["trend"]],
            "recent": [self._row(r) for r in s["recent"]],
            "sectors": [{"sector": x["sector"], "count": x["count"], "avg_score": x["average_health_score"]} for x in s["sectors"]],
        }

    # ------------------------------------------------------------------ assessments
    def _result(self, report: dict) -> dict:
        """A report from the API, in the shape the dashboard's result view uses."""
        ratios = report["ratios"]
        return {
            "id": report.get("id"),
            "probability": report["risk_score"],
            "health_score": _health(report["risk_score"]),
            "risk_level": report["risk_level"],
            "indicators": {r["key"]: r["value"] for r in ratios},
            # the model's view of each ratio, so the indicator bars agree with the warning signs
            "status": {r["key"]: "High" if r["push"] > ALERT_PUSH else "Medium" if r["push"] > 0 else "Low" for r in ratios},
            "benchmarks": {r["key"]: r["healthy_median"] for r in ratios},
            "contributions": sorted([{"feature": r["key"], "label": r["label"], "impact": r["impact"]} for r in ratios],
                                    key=lambda c: -abs(c["impact"])),
            "recommendations": report["recommendations"],
            "warning_signs": report["warning_signs"],
            "out_of_range": report["out_of_range"],
            "disclaimer": report["disclaimer"],
        }

    def predict(self, body: dict, save: bool = True) -> dict:
        try:
            runway = cash_runway(_amount(body.get("cash")), _amount(body.get("monthly_loss")))
        except ValueError as exc:
            raise ApiError(422, str(exc)) from exc
        record = {k: body.get(k) for k in ("business_name", "sector", "period", *KEYS)}
        result = self._result(self.api.assess(record, save=save))
        result["runway"] = runway   # optional, not from the model and not saved with the assessment
        return result

    def batch(self, body: dict, save: bool = True) -> dict:
        content = str(body["content"])
        res = self.api.assess_csv(content.encode("utf-8"), body.get("filename") or "upload.csv", save=save)
        # The ratios shown in the table come from the uploaded file (short keys or dataset column names)
        df = pd.read_csv(io.StringIO(content)).rename(columns={v: k for k, v in FEATURES.items()})
        rows = []
        for r, (_, src) in zip(res["results"], df.iterrows()):
            rows.append({
                "id": r.get("id"), "business_name": r["business_name"] or f"Row {r['row']}", "sector": r["sector"],
                "risk_level": r["risk_level"], "probability": r["risk_score"], "health_score": _health(r["risk_score"]),
                "indicators": {k: float(src[k]) for k in KEYS if k in src},
                "top_alert": r["warning_signs"][0] if r["warning_signs"] else None,
            })
        return {"processed": res["count"], "summary": res["levels"], "errors": [], "results": rows}

    @staticmethod
    def _row(item: dict) -> dict:
        return {"id": item["id"], "business_name": item["business_name"] or "Unnamed business", "sector": item["sector"],
                "period": item["period"], "created_at": item["created_at"], "risk_level": item["risk_level"],
                "probability": item["risk_score"], "health_score": item["health_score"], "inputs": item["ratios"]}

    def history(self, risk_level: str | None, search: str | None) -> list[dict]:
        return [self._row(i) for i in self.api.assessments(limit=500, risk_level=risk_level, search=search)["items"]]

    def detail(self, assessment_id: int) -> dict:
        item = self.api.assessment(assessment_id)
        report = self.api.assess(item["ratios"], save=False)  # full report for the saved ratios
        return {**self._row(item), "result": self._result(report)}
