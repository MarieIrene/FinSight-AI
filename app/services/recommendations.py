"""Turn a risk level and financial indicators into actionable advice."""

from __future__ import annotations

LEVEL_GUIDANCE = {
    "Low": {
        "headline": "Your business is financially healthy",
        "summary": (
            "The indicators show a low probability of financial distress. Keep the "
            "disciplines that got you here and use this stable position to grow safely."
        ),
        "actions": [
            ("Protect your cash reserve", "Keep at least 3–6 months of operating expenses as a cash buffer before taking on new commitments.", "Maintain"),
            ("Invest in measured growth", "Reinvest part of the profit in projects with a clear return (new products, markets or efficiency tools), financed mainly from own funds.", "Grow"),
            ("Keep debt under control", "Borrow only for productive assets and keep the debt-to-asset ratio below about 50%.", "Maintain"),
            ("Monitor every quarter", "Re-run this assessment each quarter to catch any early change in trend.", "Monitor"),
        ],
    },
    "Medium": {
        "headline": "Warning signs detected – act now to prevent decline",
        "summary": (
            "Some indicators are weakening. The business is not in crisis, but without "
            "corrective action the risk can move to High within a few periods."
        ),
        "actions": [
            ("Review and cut costs", "Go line by line through operating expenses; renegotiate supplier contracts and remove spending that does not generate revenue.", "Urgent"),
            ("Speed up cash collection", "Invoice promptly, shorten customer payment terms and follow up overdue receivables weekly.", "Urgent"),
            ("Restructure expensive debt", "Talk to your lenders about longer maturities or lower rates; avoid new short-term borrowing.", "Important"),
            ("Build a cash-flow forecast", "Prepare a monthly 12-month cash-flow forecast to see shortfalls before they happen.", "Important"),
            ("Monitor monthly", "Re-assess every month and consult a financial advisor if the risk keeps rising.", "Monitor"),
        ],
    },
    "High": {
        "headline": "High risk of financial failure – immediate action required",
        "summary": (
            "The indicators match the profile of businesses that later experienced "
            "financial distress. Treat this as an emergency and act this week."
        ),
        "actions": [
            ("Take control of cash today", "Build a 13-week cash-flow plan, freeze all non-essential spending and hiring, and prioritise payroll, taxes and critical suppliers.", "Critical"),
            ("Negotiate with creditors early", "Contact banks and major suppliers before missing payments to request payment plans, grace periods or debt rescheduling.", "Critical"),
            ("Seek professional advice", "Engage an accountant or business turnaround advisor immediately to assess restructuring options.", "Critical"),
            ("Raise liquidity", "Sell idle or non-core assets, collect all outstanding receivables and consider new equity from owners or investors.", "Urgent"),
            ("Fix the business model", "Identify loss-making products, branches or customers and stop or reprice them; focus on your most profitable activities.", "Urgent"),
        ],
    },
}


def indicator_alerts(ind: dict, benchmarks: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Return (alerts, strengths) based on individual indicator values."""
    benchmarks = benchmarks or {}
    alerts: list[dict] = []
    strengths: list[dict] = []

    dar = ind["debt_to_asset_ratio"]
    roa = ind["roa"]
    er = ind["expense_ratio"]
    pm = ind["profit_margin"]
    cfd = ind["cash_flow_to_debt"]
    at = ind["asset_turnover"]

    if ind["annual_revenue"] <= 0:
        alerts.append({"indicator": "Annual revenue", "severity": "high",
                       "message": "The business reports no revenue. Without sales it cannot cover any cost or debt; focus all effort on generating income."})

    if dar > 0.8:
        alerts.append({"indicator": "Debt-to-asset ratio", "severity": "high",
                       "message": f"Debt equals {dar:.0%} of assets. Creditors effectively own the business – stop new borrowing and start repaying the most expensive loans."})
    elif dar > 0.6:
        alerts.append({"indicator": "Debt-to-asset ratio", "severity": "medium",
                       "message": f"Debt is {dar:.0%} of assets, above the 60% caution level. Reduce leverage by repaying debt or adding owner capital."})
    elif dar < 0.4:
        strengths.append({"indicator": "Debt-to-asset ratio", "message": f"Low leverage ({dar:.0%} of assets) gives you room to absorb shocks."})

    if ind["net_profit"] < 0:
        alerts.append({"indicator": "Net profit / loss", "severity": "high",
                       "message": f"The business is making a loss (ROA {roa:.1%}). Identify and fix or stop loss-making activities."})
    elif roa < 0.02:
        alerts.append({"indicator": "Return on assets (ROA)", "severity": "medium",
                       "message": f"ROA is only {roa:.1%}; assets are barely generating profit. Sell idle assets or put them to more productive use."})
    elif roa >= 0.08:
        strengths.append({"indicator": "Return on assets (ROA)", "message": f"Strong ROA of {roa:.1%} – assets are used productively."})

    if ind["annual_revenue"] > 0:
        if er > 1.0:
            alerts.append({"indicator": "Operating expenses", "severity": "high",
                           "message": f"Operating expenses are {er:.0%} of revenue – you spend more than you earn. Cut costs or raise prices urgently."})
        elif er > 0.9:
            alerts.append({"indicator": "Operating expenses", "severity": "medium",
                           "message": f"Operating expenses consume {er:.0%} of revenue, leaving a thin margin. Target an expense ratio below 85%."})
        elif er < 0.8:
            strengths.append({"indicator": "Operating expenses", "message": f"Costs are well controlled at {er:.0%} of revenue."})

    if ind["cash_flow"] < 0:
        alerts.append({"indicator": "Cash flow", "severity": "high",
                       "message": "Cash flow is negative – the business is burning cash. Accelerate collections, delay non-essential purchases and secure a liquidity buffer."})
    elif ind["total_debt"] > 0 and cfd < 0.2:
        alerts.append({"indicator": "Cash flow", "severity": "medium",
                       "message": f"Cash flow covers only {cfd:.0%} of total debt per year. Repayment capacity is weak; avoid new loans."})
    elif cfd >= 0.5:
        strengths.append({"indicator": "Cash flow", "message": "Healthy cash generation relative to debt."})

    if 0 < at < 0.5:
        alerts.append({"indicator": "Asset turnover", "severity": "low",
                       "message": f"Each unit of assets generates only {at:.2f} in sales. Consider whether some assets are idle."})

    if pm > 0.1:
        strengths.append({"indicator": "Profit margin", "message": f"Profit margin of {pm:.0%} is a strong cushion."})

    order = {"high": 0, "medium": 1, "low": 2}
    alerts.sort(key=lambda a: order[a["severity"]])
    return alerts, strengths


def build_recommendations(level: str, indicators: dict, benchmarks: dict | None = None) -> dict:
    guide = LEVEL_GUIDANCE[level]
    alerts, strengths = indicator_alerts(indicators, benchmarks)
    return {
        "headline": guide["headline"],
        "summary": guide["summary"],
        "actions": [{"title": t, "detail": d, "priority": p} for t, d, p in guide["actions"]],
        "alerts": alerts,
        "strengths": strengths,
    }
