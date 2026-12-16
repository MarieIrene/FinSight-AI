"""Financial indicator helpers shared by training and the API.

Raw inputs (all in the same currency):
    annual_revenue, operating_expenses, total_debt, total_assets, cash_flow, net_profit

Derived ratios:
    debt_to_asset_ratio = total_debt / total_assets
    roa                 = net_profit / total_assets
    expense_ratio       = operating_expenses / annual_revenue
    profit_margin       = net_profit / annual_revenue
    cash_flow_to_debt   = cash_flow / total_debt
    asset_turnover      = annual_revenue / total_assets
"""

from __future__ import annotations

import numpy as np
import pandas as pd

RAW_FIELDS = [
    "annual_revenue",
    "operating_expenses",
    "total_debt",
    "total_assets",
    "cash_flow",
    "net_profit",
]

MONEY_FEATURES = RAW_FIELDS  # compressed with a signed log before modelling

MODEL_FEATURES = [
    "annual_revenue",
    "operating_expenses",
    "total_debt",
    "total_assets",
    "cash_flow",
    "net_profit",
    "debt_to_asset_ratio",
    "roa",
    "expense_ratio",
    "profit_margin",
    "cash_flow_to_debt",
    "asset_turnover",
]

FEATURE_LABELS = {
    "annual_revenue": "Annual revenue",
    "operating_expenses": "Operating expenses",
    "total_debt": "Total debt",
    "total_assets": "Total assets",
    "cash_flow": "Cash flow",
    "net_profit": "Net profit / loss",
    "debt_to_asset_ratio": "Debt-to-asset ratio",
    "roa": "Return on assets (ROA)",
    "expense_ratio": "Expense-to-revenue ratio",
    "profit_margin": "Profit margin",
    "cash_flow_to_debt": "Cash flow to debt",
    "asset_turnover": "Asset turnover",
}

# Accepted alternative column names for CSV uploads (lower-cased, spaces -> _).
COLUMN_ALIASES = {
    "revenue": "annual_revenue",
    "annual_revenue": "annual_revenue",
    "sales": "annual_revenue",
    "operating_expenses": "operating_expenses",
    "opex": "operating_expenses",
    "expenses": "operating_expenses",
    "total_debt": "total_debt",
    "debt": "total_debt",
    "total_liabilities": "total_debt",
    "total_assets": "total_assets",
    "assets": "total_assets",
    "cash_flow": "cash_flow",
    "operating_cash_flow": "cash_flow",
    "cashflow": "cash_flow",
    "net_profit": "net_profit",
    "net_income": "net_profit",
    "net_profit_or_loss": "net_profit",
    "profit": "net_profit",
    "business_name": "business_name",
    "company": "business_name",
    "company_name": "business_name",
    "name": "business_name",
    "sector": "sector",
    "industry": "sector",
}


def _safe_div(num, den, fallback, lo, hi):
    num = np.asarray(num, dtype=float)
    den = np.asarray(den, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den != 0, num / np.where(den == 0, 1, den), fallback)
    return np.clip(out, lo, hi)


def compute_ratios(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``df`` with all derived ratio columns added."""
    out = df.copy()
    out["debt_to_asset_ratio"] = _safe_div(out.total_debt, out.total_assets, 1.0, 0, 5)
    out["roa"] = _safe_div(out.net_profit, out.total_assets, 0.0, -3, 3)
    out["expense_ratio"] = _safe_div(out.operating_expenses, out.annual_revenue, 3.0, 0, 5)
    out["profit_margin"] = _safe_div(out.net_profit, out.annual_revenue, -1.0, -3, 1)
    # No debt at all is the healthiest case: treat as a strong coverage ratio.
    out["cash_flow_to_debt"] = _safe_div(out.cash_flow, out.total_debt, 2.0, -3, 3)
    out.loc[out.total_debt <= 0, "cash_flow_to_debt"] = np.where(
        out.loc[out.total_debt <= 0, "cash_flow"] >= 0, 2.0, -1.0
    )
    out["asset_turnover"] = _safe_div(out.annual_revenue, out.total_assets, 0.0, 0, 10)
    return out


def signed_log(values) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    return np.sign(values) * np.log1p(np.abs(values))


def to_model_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Build the model-ready feature matrix (ratios added, money log-scaled)."""
    full = compute_ratios(df)
    frame = full[MODEL_FEATURES].astype(float).copy()
    for col in MONEY_FEATURES:
        frame[col] = signed_log(frame[col])
    return frame


def validate_record(rec: dict) -> list[str]:
    """Return human-readable validation errors for one business record."""
    errors = []
    for field in RAW_FIELDS:
        val = rec.get(field)
        if val is None or (isinstance(val, float) and np.isnan(val)):
            errors.append(f"{FEATURE_LABELS[field]} is required.")
    if errors:
        return errors
    if rec["total_assets"] <= 0:
        errors.append("Total assets must be greater than zero.")
    for field in ("annual_revenue", "operating_expenses", "total_debt"):
        if rec[field] < 0:
            errors.append(f"{FEATURE_LABELS[field]} cannot be negative.")
    return errors


def normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map uploaded CSV headers onto the canonical field names."""
    rename = {}
    for col in df.columns:
        key = str(col).strip().lower().replace(" ", "_").replace("-", "_").replace("/", "_")
        if key in COLUMN_ALIASES:
            rename[col] = COLUMN_ALIASES[key]
    return df.rename(columns=rename)
