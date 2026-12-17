"""FinSight AI early-warning model: REST API.

Serves the model in ``app/services/risk_model.py`` over HTTP, so the dashboard (or any
other app) can use it without loading the model itself.

Run locally:
    uvicorn app.risk_api:app --reload --port 8000
Then open http://127.0.0.1:8000/docs for the interactive documentation.

How the parts fit together:
    dashboard --HTTP/JSON--> this API --> RiskModel (app/services/risk_model.py)
                                      --> Database  (app/database.py: SQLite or PostgreSQL)

Settings (environment variables, all optional):
    DATABASE_URL            database connection (default: SQLite file artifacts/finsight.db)
    FINSIGHT_API_KEY        if set, every /v1 request must send it in the X-API-Key header
    FINSIGHT_CORS_ORIGINS   comma-separated browser origins allowed to call the API (default: none)
    FINSIGHT_MAX_BATCH      maximum businesses per batch request (default: 5000)
"""

from __future__ import annotations

import io
import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal

import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, Security, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field

from app.database import Database
from app.services.risk_model import FEATURES, InputError, RiskModel

API_KEY = os.getenv("FINSIGHT_API_KEY") or None
CORS_ORIGINS = [o.strip() for o in os.getenv("FINSIGHT_CORS_ORIGINS", "").split(",") if o.strip()]
MAX_BATCH = int(os.getenv("FINSIGHT_MAX_BATCH", "5000"))
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

state: dict = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    state["model"] = RiskModel.load()  # loaded once at start-up (trains it if the file is missing)
    db = Database()                     # DATABASE_URL, or a local SQLite file
    db.init()                           # creates the table if needed
    state["db"] = db
    yield
    db.engine.dispose()
    state.clear()


app = FastAPI(
    title="FinSight AI: Business Failure Early Warning API",
    description=(
        "Scores a business's risk of failure from 4 financial ratios and explains the result.\n\n"
        "**Inputs use the training dataset's 0-1 scale** (Taiwanese bankruptcy data): see `GET /v1/model` "
        "for each ratio's range and typical values. The risk score is a ranking, not a probability, and "
        "the result is an early warning, not a forecast of failure within a set time."
    ),
    version="1.0.0",
    lifespan=lifespan,
)
if CORS_ORIGINS:
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"],
                       allow_headers=["*"])

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(key: str | None = Security(_api_key_header)) -> None:
    if API_KEY and not (key and secrets.compare_digest(key, API_KEY)):
        raise HTTPException(401, "Missing or wrong API key (send it in the X-API-Key header).")


def get_model() -> RiskModel:
    model = state.get("model")
    if model is None:
        raise HTTPException(503, "Model is not loaded yet.")
    return model


def get_db() -> Database:
    db = state.get("db")
    if db is None:
        raise HTTPException(503, "Database is not connected yet.")
    return db


# ------------------------------------------------------------------------- schemas
class BusinessRatios(BaseModel):
    """The 4 ratios, on the training dataset's 0-1 scale."""

    model_config = ConfigDict(json_schema_extra={"example": {
        "business_name": "Example Ltd",
        "sector": "Retail",
        "period": "FY2025",
        "net_income_to_assets": 0.782938,
        "debt_ratio": 0.201227,
        "cash_flow_to_assets": 0.635461,
        "asset_turnover": 0.029985,
    }})

    business_name: str | None = Field(None, max_length=120, description="Optional; returned as is")
    sector: str | None = Field(None, max_length=60, description="Optional, e.g. Retail")
    period: str | None = Field(None, max_length=30, description="Optional, e.g. FY2025")
    net_income_to_assets: float = Field(..., allow_inf_nan=False, description="Net income / total assets")
    debt_ratio: float = Field(..., allow_inf_nan=False, description="Total debt / total assets")
    cash_flow_to_assets: float = Field(..., allow_inf_nan=False, description="Cash flow / total assets")
    asset_turnover: float = Field(..., allow_inf_nan=False, description="Revenue / total assets")


class RatioDetail(BaseModel):
    key: str
    label: str
    meaning: str
    value: float
    healthy_median: float
    failed_median: float
    percentile: float = Field(description="Where the value sits among training companies (0-100)")
    push: float = Field(description="How much this ratio raises (+) or lowers (-) the risk")
    impact: float = Field(description="Risk score drop if only this ratio were at a typical healthy level")
    is_warning: bool


class Assessment(BaseModel):
    id: int | None = Field(None, description="Database id when the assessment was saved")
    business_name: str | None = None
    sector: str | None = None
    period: str | None = None
    risk_level: Literal["Low", "Medium", "High"]
    risk_score: float = Field(description="0-1, higher = riskier. A ranking, not a probability.")
    warning_signs: list[str]
    advice: list[str]
    recommendations: dict = Field(description="headline, summary, actions (title, detail, priority), alerts, strengths")
    ratios: list[RatioDetail]
    out_of_range: list[str] = Field(description="Ratios outside the range seen in training")
    model_version: str
    disclaimer: str


class BatchRequest(BaseModel):
    businesses: list[BusinessRatios] = Field(..., min_length=1)


class BatchRow(BaseModel):
    row: int
    id: int | None = None
    business_name: str | None = None
    sector: str | None = None
    risk_level: Literal["Low", "Medium", "High"]
    risk_score: float
    warning_signs: list[str]
    out_of_range: list[str]


class BatchResponse(BaseModel):
    count: int
    levels: dict[str, int]
    results: list[BatchRow]
    model_version: str
    disclaimer: str




# --------------------------------------------------------------------------- routes
@app.get("/health", tags=["service"])
def health():
    """Status of every part: the API itself, the model and the database.
    (No API key needed: for load balancers, Docker and the dashboard's status badge.)"""
    model, db = state.get("model"), state.get("db")
    db_ok = bool(db and db.ping())
    return {
        "status": "ok" if model and db_ok else "degraded",
        "model_loaded": model is not None,
        "model_version": model.bundle["model_version"] if model else None,
        "database": {"connected": db_ok, "type": db.kind if db else None},
    }


@app.get("/v1/model", tags=["model"], dependencies=[Depends(require_api_key)])
def model_info(model: RiskModel = Depends(get_model)):
    """Model version, inputs (with ranges and typical values), risk-level cut-offs and scores."""
    return model.info()


@app.get("/v1/examples", tags=["model"], dependencies=[Depends(require_api_key)])
def examples(model: RiskModel = Depends(get_model)):
    """Ready-made example businesses, in the same format as the /v1/assess input."""
    return model.bundle["examples"]


@app.get("/v1/template.csv", tags=["model"], response_class=PlainTextResponse,
         dependencies=[Depends(require_api_key)])
def csv_template(model: RiskModel = Depends(get_model)):
    """CSV layout for /v1/assess/csv, with 2 example rows."""
    return PlainTextResponse(model.template().to_csv(index=False), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=finsight_template.csv"})


SAVE_QUERY = Query(True, description="Save the result in the database (shows up in /v1/assessments)")


@app.post("/v1/assess", response_model=Assessment, tags=["assess"], dependencies=[Depends(require_api_key)])
def assess(business: BusinessRatios, save: bool = SAVE_QUERY,
           model: RiskModel = Depends(get_model), db: Database = Depends(get_db)):
    """Assess one business: risk level, score, warning signs, advice and per-ratio details."""
    meta = {"business_name": business.business_name, "sector": business.sector, "period": business.period}
    ratios = business.model_dump(exclude=set(meta))
    report = model.assess(ratios)
    result = {"id": None, **meta, **report}
    if save:
        result["id"] = db.save([{**ratios, **result}], "single", report["model_version"])[0]
    return result


def _score_frame(model: RiskModel, df: pd.DataFrame) -> pd.DataFrame:
    if len(df) > MAX_BATCH:
        raise HTTPException(413, f"Too many businesses: {len(df)} (maximum {MAX_BATCH}).")
    try:
        return model.predict(df)
    except InputError as e:
        raise HTTPException(422, str(e)) from e


def _batch_response(model: RiskModel, db: Database, df: pd.DataFrame, source: str, save: bool) -> dict:
    out = _score_frame(model, df).rename(columns={v: k for k, v in FEATURES.items()})
    def column(name):
        return out[name] if name in out else pd.Series([None] * len(out), index=out.index)

    def text_or_none(value):
        return None if pd.isna(value) else str(value)

    names, sectors, periods = column("business_name"), column("sector"), column("period")
    results = [
        {"row": i + 1,
         "business_name": text_or_none(name),
         "sector": text_or_none(sector),
         "risk_level": level,
         "risk_score": float(score),
         "warning_signs": [w for w in warn.split("; ") if w],
         "out_of_range": [r for r in oor.split(", ") if r]}
        for i, (name, sector, level, score, warn, oor) in enumerate(zip(
            names, sectors, out["risk_level"], out["risk_score"], out["warning_signs"], out["out_of_range"]))
    ]
    if save:
        rows = [{**res, "period": text_or_none(periods.iloc[i]), **{k: float(out.iloc[i][k]) for k in FEATURES}}
                for i, res in enumerate(results)]
        for res, new_id in zip(results, db.save(rows, source, model.bundle["model_version"])):
            res["id"] = new_id
    counts = out["risk_level"].value_counts()
    return {"count": len(results),
            "levels": {lvl: int(counts.get(lvl, 0)) for lvl in ("Low", "Medium", "High")},
            "results": results,
            "model_version": model.bundle["model_version"],
            "disclaimer": model.info()["disclaimer"]}


@app.post("/v1/assess/batch", response_model=BatchResponse, tags=["assess"],
          dependencies=[Depends(require_api_key)])
def assess_batch(request: BatchRequest, save: bool = SAVE_QUERY,
                 model: RiskModel = Depends(get_model), db: Database = Depends(get_db)):
    """Assess many businesses sent as JSON."""
    df = pd.DataFrame([b.model_dump() for b in request.businesses])
    return _batch_response(model, db, df, "batch", save)


@app.post("/v1/assess/csv", tags=["assess"], dependencies=[Depends(require_api_key)])
async def assess_csv(
    file: UploadFile = File(..., description="CSV with the 4 ratio columns (see /v1/template.csv)"),
    output: Literal["json", "csv"] = Query("json", description="json, or csv to download the results"),
    save: bool = SAVE_QUERY,
    model: RiskModel = Depends(get_model),
    db: Database = Depends(get_db),
):
    """Assess many businesses from an uploaded CSV. Columns may use the short keys or the
    original dataset column names; extra columns (e.g. business_name) are kept."""
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Please upload a .csv file.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (maximum 10 MB).")
    try:
        df = pd.read_csv(io.BytesIO(content))
    except Exception as e:
        raise HTTPException(400, f"Could not read the CSV: {e}") from e
    if df.empty:
        raise HTTPException(400, "The CSV has no rows.")
    response = _batch_response(model, db, df, "csv", save)
    if output == "csv":
        out = _score_frame(model, df)
        if save:
            out.insert(0, "id", [r["id"] for r in response["results"]])
        return PlainTextResponse(out.to_csv(index=False), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=finsight_results.csv"})
    return response


# ------------------------------------------------------------- saved assessments (database)
@app.get("/v1/assessments", tags=["history"], dependencies=[Depends(require_api_key)])
def list_assessments(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    risk_level: Literal["Low", "Medium", "High"] | None = None,
    search: str | None = Query(None, max_length=120, description="Part of a business name or sector"),
    db: Database = Depends(get_db),
):
    """Saved assessments, newest first. Returns {"total": ..., "items": [...]}."""
    return db.list(limit=limit, offset=offset, risk_level=risk_level, search=search)


@app.get("/v1/assessments/{assessment_id}", tags=["history"], dependencies=[Depends(require_api_key)])
def get_assessment(assessment_id: int, db: Database = Depends(get_db)):
    item = db.get(assessment_id)
    if item is None:
        raise HTTPException(404, "Assessment not found.")
    return item


@app.delete("/v1/assessments/{assessment_id}", tags=["history"], dependencies=[Depends(require_api_key)])
def delete_assessment(assessment_id: int, db: Database = Depends(get_db)):
    if not db.delete(assessment_id):
        raise HTTPException(404, "Assessment not found.")
    return {"deleted": assessment_id}


@app.delete("/v1/assessments", tags=["history"], dependencies=[Depends(require_api_key)])
def clear_assessments(confirm: bool = Query(False, description="Must be true: deletes every saved assessment"),
                      db: Database = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "Add ?confirm=true to delete every saved assessment.")
    return {"deleted": db.clear()}


@app.get("/v1/stats", tags=["history"], dependencies=[Depends(require_api_key)])
def stats(db: Database = Depends(get_db)):
    """Everything the dashboard overview shows: totals, count per risk level, average health score,
    daily trend, counts per sector and the most recent assessments."""
    return db.stats()
