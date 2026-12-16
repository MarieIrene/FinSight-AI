"""FinSight AI - FastAPI backend.

Run:
    uvicorn app.main:app --reload
Then open http://127.0.0.1:8000
"""

from __future__ import annotations

import io

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from app.services import model_service, storage
from app.utils.config import PROJECT_ROOT
from app.utils.financials import RAW_FIELDS, normalise_columns, validate_record

FRONTEND_DIR = PROJECT_ROOT / "app" / "components"
MAX_BATCH_ROWS = 5000

app = FastAPI(
    title="FinSight AI API",
    description="Business Failure Early Warning System - predicts financial distress risk.",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ----------------------------------------------------------------------- schemas
class BusinessInput(BaseModel):
    business_name: str | None = Field(None, max_length=120)
    sector: str | None = Field(None, max_length=60)
    period: str | None = Field(None, max_length=30, description="e.g. FY2025")
    annual_revenue: float = Field(..., ge=0)
    operating_expenses: float = Field(..., ge=0)
    total_debt: float = Field(..., ge=0)
    total_assets: float = Field(..., gt=0)
    cash_flow: float
    net_profit: float

    @model_validator(mode="after")
    def _finite(self):
        for f in RAW_FIELDS:
            v = getattr(self, f)
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError(f"{f} must be a finite number")
        return self


def _require_model():
    if not model_service.is_ready():
        raise HTTPException(503, "Model not trained yet. Run `python train_model.py`.")


# --------------------------------------------------------------------------- api
@app.get("/api/health")
def health():
    return {"status": "ok", "model_ready": model_service.is_ready()}


@app.get("/api/model")
def model_info():
    _require_model()
    return {**model_service.model_summary(), "metrics": model_service.load_metrics()}


@app.post("/api/predict")
def predict(payload: BusinessInput, save: bool = Query(True)):
    _require_model()
    data = payload.model_dump()
    result = model_service.predict_one(data)
    if save:
        meta = {k: data[k] for k in ("business_name", "sector", "period")}
        result["id"] = storage.save_assessment(meta, {k: data[k] for k in RAW_FIELDS}, result)
    return result


@app.post("/api/predict/batch")
async def predict_batch(file: UploadFile = File(...), save: bool = Query(True)):
    _require_model()
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Please upload a .csv file.")
    content = await file.read()
    try:
        df = normalise_columns(pd.read_csv(io.BytesIO(content)))
    except Exception as exc:  # noqa: BLE001 - report any parsing problem to the user
        raise HTTPException(400, f"Could not read CSV: {exc}") from exc

    missing = [f for f in RAW_FIELDS if f not in df.columns]
    if missing:
        raise HTTPException(400, f"Missing required columns: {', '.join(missing)}")
    if len(df) > MAX_BATCH_ROWS:
        raise HTTPException(400, f"Too many rows (max {MAX_BATCH_ROWS}).")

    for f in RAW_FIELDS:
        df[f] = pd.to_numeric(df[f], errors="coerce")

    valid_idx, errors = [], []
    for i, rec in df.iterrows():
        errs = validate_record({f: rec[f] for f in RAW_FIELDS})
        if errs:
            errors.append({"row": int(i) + 2, "errors": errs})
        else:
            valid_idx.append(i)

    rows = []
    if valid_idx:
        valid = df.loc[valid_idx].reset_index(drop=True)
        preds = model_service.predict_frame(valid, explain=False)
        for i, pred in enumerate(preds):
            rec = valid.iloc[i]
            name = str(rec.get("business_name", "")) if "business_name" in valid else ""
            name = name if name and name != "nan" else f"Row {valid_idx[i] + 2}"
            sector = str(rec.get("sector")) if "sector" in valid and pd.notna(rec.get("sector")) else None
            inputs = {f: float(rec[f]) for f in RAW_FIELDS}
            item = {
                "business_name": name,
                "sector": sector,
                "probability": pred["probability"],
                "risk_level": pred["risk_level"],
                "health_score": pred["health_score"],
                "indicators": pred["indicators"],
                "top_alert": (pred["recommendations"]["alerts"] or [{}])[0].get("message"),
                "headline": pred["recommendations"]["headline"],
            }
            if save:
                item["id"] = storage.save_assessment(
                    {"business_name": name, "sector": sector, "period": "Batch upload"}, inputs, pred
                )
            rows.append(item)

    summary = {lvl: sum(r["risk_level"] == lvl for r in rows) for lvl in ("Low", "Medium", "High")}
    return {"processed": len(rows), "summary": summary, "results": rows, "errors": errors}


@app.get("/api/template.csv", response_class=PlainTextResponse)
def csv_template():
    return PlainTextResponse(
        "business_name,sector,annual_revenue,operating_expenses,total_debt,total_assets,cash_flow,net_profit\n"
        "Kigali Fresh Foods,Retail,850000,690000,210000,620000,120000,105000\n"
        "Umoja Textiles,Manufacturing,1200000,1080000,640000,900000,35000,42000\n"
        "Sunrise Lodge,Hospitality,300000,345000,520000,560000,-40000,-75000\n",
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=finsight_template.csv"},
    )


@app.get("/api/assessments")
def assessments(
    risk_level: str | None = Query(None, pattern="^(Low|Medium|High)$"),
    search: str | None = Query(None, max_length=100),
    limit: int = Query(500, ge=1, le=5000),
):
    return storage.list_assessments(limit=limit, risk_level=risk_level, search=search)


@app.get("/api/assessments/{assessment_id}")
def assessment_detail(assessment_id: int):
    item = storage.get_assessment(assessment_id)
    if not item:
        raise HTTPException(404, "Assessment not found")
    return item


@app.delete("/api/assessments/{assessment_id}")
def assessment_delete(assessment_id: int):
    if not storage.delete_assessment(assessment_id):
        raise HTTPException(404, "Assessment not found")
    return {"deleted": assessment_id}


@app.delete("/api/assessments")
def assessments_clear():
    return {"deleted": storage.clear_assessments()}


@app.get("/api/stats")
def dashboard_stats():
    return storage.stats()


# ---------------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND_DIR / "index.html")
