"""Turn a risk level and the model's view of each ratio into actionable advice.

Based on the dashboard team's original recommendations module (level guidance, alerts, strengths),
adapted to the 4 ratios the model uses. The High-risk plan is ordered by urgency with a time frame
for each step, because a business close to failure needs to know what to do first.
"""

from __future__ import annotations

import calendar
from datetime import date

LEVEL_GUIDANCE = {
    "Low": {
        "headline": "Your business is financially healthy",
        "summary": (
            "The ratios look like those of companies that stayed in business. Keep the "
            "disciplines that got you here and use this stable position to grow safely."
        ),
        "actions": [
            ("Protect your cash reserve", "Keep at least 3–6 months of operating expenses as a cash buffer before taking on new commitments.", "Maintain"),
            ("Invest in measured growth", "Reinvest part of the profit in projects with a clear return (new products, markets or efficiency tools), financed mainly from own funds.", "Grow"),
            ("Keep debt under control", "Borrow only for assets that produce income, and keep debt well below what the business owns.", "Maintain"),
            ("Monitor every quarter", "Re-run this assessment each quarter to catch any early change in trend.", "Monitor"),
        ],
    },
    "Medium": {
        "headline": "Warning signs detected – act now to prevent decline",
        "summary": (
            "Some ratios look like those of companies that later failed. The business is not in crisis, "
            "but without corrective action the risk can move to High within a few periods."
        ),
        "actions": [
            ("Review and cut costs", "Go line by line through operating expenses; renegotiate supplier contracts and remove spending that does not generate revenue.", "Urgent"),
            ("Speed up cash collection", "Invoice promptly, shorten customer payment terms and follow up overdue receivables weekly.", "Urgent"),
            ("Restructure expensive debt", "Talk to your lenders about longer repayment periods or lower rates; avoid new short-term borrowing.", "Important"),
            ("Build a cash-flow forecast", "Prepare a monthly 12-month cash-flow forecast to see shortfalls before they happen.", "Important"),
            ("Monitor monthly", "Re-assess every month and consult a financial adviser if the risk keeps rising.", "Monitor"),
        ],
    },
    "High": {
        "headline": "High risk of business failure – immediate action required",
        "summary": (
            "The ratios match the profile of companies that went bankrupt. Treat this as an emergency: "
            "follow the steps below in order, starting this week. The earlier you act, the more options you keep."
        ),
        "actions": [
            ("This week: take control of cash",
             "List every payment due in the next 13 weeks and the cash expected in. Freeze non-essential spending, hiring and owner "
             "withdrawals. Pay in this order: salaries, taxes, then the suppliers you cannot operate without.", "Critical"),
            ("This week: talk to your bank and main creditors",
             "Contact them before you miss a payment. Ask for a payment plan, a grace period or longer repayment terms, and get "
             "every agreement in writing. Do not take new expensive short-term loans to pay old ones.", "Critical"),
            ("Within 2 weeks: get professional help",
             "Bring in an accountant or business-recovery adviser to check the figures and explain your options, including a formal "
             "restructuring with creditors, while there is still time to use them.", "Critical"),
            ("Within 30 days: raise cash",
             "Collect all overdue customer payments (a small discount for paying now can help), sell idle equipment and excess stock, "
             "and ask owners or investors for new capital rather than more debt.", "Urgent"),
            ("Within 30 days: stop the losses",
             "Find the products, branches or customers that lose money and stop or reprice them. Cut every cost that does not "
             "help bring in revenue.", "Urgent"),
            ("Every week: track recovery",
             "Update the cash plan weekly and re-run this assessment with new figures each month to check the warning signs are easing.", "Monitor"),
        ],
    },
}

# "How soon?" The training data has no dates (no year for the accounts, no bankruptcy date), so the
# time to failure cannot be estimated. Say so plainly, and say what the level means for timing instead.
TIMING = {
    "Low": "No warning signs now. Re-assess every quarter.",
    "Medium": "Act within the next few weeks and re-assess monthly. FinSight cannot predict an exact failure date.",
    "High": "Urgent: start the plan below this week. FinSight cannot predict an exact failure date.",
}

# Per-ratio messages, used when the model says a ratio pushes the risk up (alert) or down (strength).
RATIO_ALERT = {
    "net_income_to_assets": "Profit after interest is low for the size of the business. Review prices and the biggest costs, and check how much of the profit goes to interest.",
    "debt_ratio": "Debt is high compared with what the business owns. Stop new borrowing and plan to repay or restructure the most expensive debt first.",
    "cash_flow_to_assets": "Little cash is coming in compared with what the business owns. Speed up collection from customers and keep a cash reserve for bills.",
    "asset_turnover": "Sales are low compared with what the business owns. Look for ways to grow sales, or sell assets that are not producing revenue.",
}
RATIO_STRENGTH = {
    "net_income_to_assets": "Profit after interest is solid for the size of the business.",
    "debt_ratio": "Debt is low compared with what the business owns, which gives room to absorb shocks.",
    "cash_flow_to_assets": "The business generates healthy cash for its size.",
    "asset_turnover": "Sales are strong compared with what the business owns.",
}
ALERT_PUSH = 0.25    # same rule as the model's warning signs
STRONG_PUSH = 1.0    # a ratio pushing this hard is a "high" severity alert


def ratio_alerts(ratios: list[dict]) -> tuple[list[dict], list[dict]]:
    """(alerts, strengths) from the model's per-ratio details: label, push (effect on the risk)."""
    alerts, strengths = [], []
    for r in sorted(ratios, key=lambda r: -r["push"]):
        if r["push"] > ALERT_PUSH:
            alerts.append({"indicator": r["label"], "key": r["key"],
                           "severity": "high" if r["push"] > STRONG_PUSH else "medium",
                           "message": RATIO_ALERT[r["key"]]})
        elif r["push"] < -ALERT_PUSH:
            strengths.append({"indicator": r["label"], "key": r["key"], "message": RATIO_STRENGTH[r["key"]]})
    return alerts, strengths


def build_recommendations(level: str, ratios: list[dict]) -> dict:
    guide = LEVEL_GUIDANCE[level]
    alerts, strengths = ratio_alerts(ratios)
    return {
        "headline": guide["headline"],
        "summary": guide["summary"],
        "timing": TIMING[level],
        "actions": [{"title": t, "detail": d, "priority": p} for t, d, p in guide["actions"]],
        "alerts": alerts,
        "strengths": strengths,
    }


# ---------------------------------------------------------------------------- cash runway
def _month_label(months_ahead: float, today: date | None = None) -> str:
    today = today or date.today()
    total = today.year * 12 + (today.month - 1) + int(months_ahead)
    return f"{calendar.month_name[total % 12 + 1]} {total // 12}"


def cash_runway(cash: float | None, monthly_loss: float | None, today: date | None = None) -> dict | None:
    """How long the business's cash lasts at its current monthly loss.

    A plain calculation (cash / monthly loss), separate from the AI model: the model's
    training data has no dates, so it cannot say when a business might fail. Both amounts
    must be in the same currency. Returns None when either amount is missing.
    """
    if cash is None or monthly_loss is None:
        return None
    cash, monthly_loss = float(cash), float(monthly_loss)
    if cash < 0 or monthly_loss < 0:
        raise ValueError("Cash and monthly loss cannot be negative.")
    note = "Simple calculation: cash available / average monthly loss. It is separate from the AI model and assumes the loss stays the same."
    if monthly_loss == 0:
        return {"months": None, "status": "Low", "out_of_cash": None, "note": note,
                "message": "Not losing cash: at the current rate, cash does not run out."}
    if cash == 0:
        return {"months": 0.0, "status": "High", "out_of_cash": _month_label(0, today), "note": note,
                "message": "No cash left to cover the monthly loss."}
    months = cash / monthly_loss
    when = _month_label(months, today)
    if months < 3:
        status = "High"
    elif months < 12:
        status = "Medium"
    else:
        status = "Low"
    shown = "less than 1 month" if months < 1 else f"about {months:.0f} month{'s' if round(months) != 1 else ''}"
    return {"months": round(months, 1), "status": status, "out_of_cash": when, "note": note,
            "message": f"At the current loss, cash runs out in {shown} (around {when})."}
