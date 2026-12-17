"""Python client for the FinSight AI API: what the Streamlit dashboard uses to talk to the backend.

    from app.client import FinSightClient, ApiError

    api = FinSightClient()                      # reads FINSIGHT_API_URL and FINSIGHT_API_KEY
    api.health()                                # {"status": "ok", "model_loaded": True, "database": {...}}
    report = api.assess({"business_name": "Example Ltd", "net_income_to_assets": 0.78,
                         "debt_ratio": 0.20, "cash_flow_to_assets": 0.63, "asset_turnover": 0.03})
    api.assessments(limit=20)                   # history saved in the database
    api.stats()                                 # totals per risk level

Every method returns the API's JSON as Python dicts and lists. Errors raise ``ApiError``,
whose message is the API's explanation (for example "Missing ratio(s): debt_ratio").
"""

from __future__ import annotations

import os
from typing import Any, BinaryIO

import requests


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class FinSightClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout: float = 30):
        self.base_url = (base_url or os.getenv("FINSIGHT_API_URL") or "http://localhost:8000").rstrip("/")
        self.session = requests.Session()
        key = api_key if api_key is not None else os.getenv("FINSIGHT_API_KEY")
        if key:
            self.session.headers["X-API-Key"] = key
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs) -> Any:
        try:
            r = self.session.request(method, f"{self.base_url}{path}", timeout=self.timeout, **kwargs)
        except requests.RequestException as e:
            raise ApiError(0, f"Cannot reach the FinSight API at {self.base_url}: {e}") from e
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            if isinstance(detail, list):  # FastAPI validation errors
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail)
            raise ApiError(r.status_code, str(detail))
        return r.text if r.headers.get("content-type", "").startswith("text/") else r.json()

    # ---- service and model
    def health(self) -> dict:
        return self._request("GET", "/health")

    def model_info(self) -> dict:
        return self._request("GET", "/v1/model")

    def examples(self) -> dict:
        return self._request("GET", "/v1/examples")

    def template_csv(self) -> str:
        return self._request("GET", "/v1/template.csv")

    # ---- assessments
    def assess(self, business: dict, save: bool = True) -> dict:
        return self._request("POST", "/v1/assess", params={"save": save}, json=business)

    def assess_batch(self, businesses: list[dict], save: bool = True) -> dict:
        return self._request("POST", "/v1/assess/batch", params={"save": save}, json={"businesses": businesses})

    def assess_csv(self, file: bytes | BinaryIO, filename: str = "businesses.csv", save: bool = True,
                   output: str = "json") -> dict | str:
        """Upload a CSV (bytes or a file object, e.g. st.file_uploader(...).getvalue())."""
        return self._request("POST", "/v1/assess/csv", params={"save": save, "output": output},
                             files={"file": (filename, file, "text/csv")})

    # ---- history (database)
    def assessments(self, limit: int = 50, offset: int = 0, risk_level: str | None = None,
                    search: str | None = None) -> dict:
        params = {"limit": limit, "offset": offset, "risk_level": risk_level, "search": search}
        return self._request("GET", "/v1/assessments", params={k: v for k, v in params.items() if v is not None})

    def assessment(self, assessment_id: int) -> dict:
        return self._request("GET", f"/v1/assessments/{assessment_id}")

    def delete_assessment(self, assessment_id: int) -> dict:
        return self._request("DELETE", f"/v1/assessments/{assessment_id}")

    def clear_assessments(self) -> dict:
        return self._request("DELETE", "/v1/assessments", params={"confirm": True})

    def stats(self) -> dict:
        return self._request("GET", "/v1/stats")
