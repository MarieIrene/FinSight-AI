# FinSight AI model: guide for the dashboard

This is everything you need to use the early-warning model in the Streamlit dashboard. The model is finished and tested. You only call it; you never need to retrain it or touch the notebooks.

## 1. Setup

```bash
pip install -r requirements.txt
python train_risk_model.py   # optional: the model also trains itself on first use (about 5 seconds)
```

The model file is `artifacts/models/finsight_improved_model.joblib`. It is not in Git, because `artifacts/` is ignored. If the file is missing, or was made with a different scikit-learn version, `RiskModel.load()` retrains it from `data/processed/data_clean.csv` and saves it. So it works the same on your machine and on Streamlit Community Cloud.

## 2. Use it in Streamlit

```python
import streamlit as st
from app.services.risk_model import RiskModel, InputError

@st.cache_resource          # load once, not on every click
def get_model():
    return RiskModel.load()

model = get_model()

try:
    report = model.assess({
        "net_income_to_assets": 0.78,
        "debt_ratio": 0.20,
        "cash_flow_to_assets": 0.63,
        "asset_turnover": 0.03,
    })
except InputError as e:      # missing or non-numeric ratio
    st.error(str(e))
```

| Method | Use it for | Returns |
|---|---|---|
| `model.assess(record)` | One business (a form) | dict: the full report (section 4) |
| `model.predict(df)` | Many businesses (CSV upload) | the same DataFrame plus `risk_score`, `risk_level`, `warning_signs`, `out_of_range` columns |
| `model.info()` | A "Model" or "About" page | version, inputs with ranges and typical values, cut-offs, scores, examples, disclaimer |
| `model.template()` | A "download CSV template" button | DataFrame with the right columns and 2 example rows |
| `model.bundle["examples"]` | "Try an example" buttons | `{"Typical healthy company": {...}, "Typical company that went bankrupt": {...}}` |

## 3. Inputs: 4 ratios

| Key | Label to show | What it means | Typical healthy | Typical failed | Allowed range |
|---|---|---|---|---|---|
| `net_income_to_assets` | Net income / total assets | Profit left after all costs and interest, per franc owned | 0.811 | 0.766 | 0.680 – 0.888 |
| `debt_ratio` | Debt ratio | Share of what the business owns paid for with debt | 0.109 | 0.187 | 0.014 – 0.239 |
| `cash_flow_to_assets` | Cash flow / total assets | Cash generated per franc owned | 0.646 | 0.639 | 0.524 – 0.806 |
| `asset_turnover` | Revenue / total assets | Sales per franc owned | 0.121 | 0.084 | 0.009 – 0.523 |

Take the exact numbers from `model.info()["inputs"]` (`min`, `max`, `healthy_median`, `failed_median`) instead of copying this table. They are useful as slider limits and default values.

**Important: the values use the dataset's own scale.** The Taiwanese dataset publishes every ratio on a 0–1 scale, so a "debt ratio" of 0.20 here is high, even though a real debt ratio of 0.20 would be low. Do **not** compute ratios from raw money amounts (revenue, debt in francs...) and feed them in: the risk levels would be wrong. Inputs should be entered on this scale, uploaded in this format, or started from the examples. Showing each value's `percentile` (see below) helps users understand where a business stands.

CSV uploads may use either the short keys above or the original dataset column names (`Net Income to Total Assets`, `Debt ratio %`, `Cash Flow to Total Assets`, `Total Asset Turnover`). Any extra columns, such as `business_name`, are kept in the output.

## 4. Output of `assess()`

```json
{
  "risk_level": "High",
  "risk_score": 0.9022,
  "warning_signs": ["Debt is high compared with what the business owns", "..."],
  "advice": ["Avoid new borrowing; plan to repay or restructure the most expensive debt first.", "..."],
  "ratios": [
    {"key": "debt_ratio", "label": "Debt ratio", "meaning": "...", "value": 0.2012,
     "healthy_median": 0.1095, "failed_median": 0.1875, "percentile": 94.7,
     "push": 2.699, "is_warning": true},
    "... one entry per ratio, biggest risk driver first ..."
  ],
  "out_of_range": [],
  "model_version": "finsight-lr4-1.0",
  "disclaimer": "The risk level compares these accounts with companies that went bankrupt. ..."
}
```

| Field | Meaning | How to show it |
|---|---|---|
| `risk_level` | `Low`, `Medium` or `High` | The headline. Use colour **plus** icon and text (for example ✅ Low, ⚠️ Medium, ⛔ High), never colour alone |
| `risk_score` | 0–1, higher = riskier | A bar or "score 90/100". **Do not call it a probability**: it is a ranking, not the chance of failing |
| `warning_signs` | Plain sentences, most important first | A bullet list under the level. It is empty when nothing stands out |
| `advice` | One action per warning sign, same order | "What you can do" |
| `ratios[].percentile` | Where this value sits among all training companies (0–100) | "Higher debt than 95% of companies" |
| `ratios[].push` | How much this ratio raises (+) or lowers (−) the risk | A bar chart of risk drivers |
| `out_of_range` | Ratios outside the range seen in training | A warning: "this value is unusual; the result may be less reliable" |
| `disclaimer` | Fixed text | Always visible near the result |

**What the levels mean (test data, 1,364 companies):**

| Level | Score | Companies | Really went bankrupt | Message for the user |
|---|---|---|---|---|
| Low | below 0.20 | 907 | 2 (0.2%) | No warning |
| Medium | 0.20 – 0.71 | 335 | 10 (3.0%) | Check your accounts soon |
| High | 0.71 and above | 122 | 32 (26.2%) | Act now |

## 5. Rules for the dashboard
- **Don't promise a time frame.** The data has no dates, so we can't say "you will fail within a year". Use the `disclaimer` text, or wording like "your accounts look similar to businesses that failed".
- **Don't hard-code the cut-offs, examples or scores.** Read them from `model.info()`, so the dashboard stays correct if the model is retrained.
- **Show the result with its reasons.** A level without `warning_signs` and `advice` is far less useful to a business owner.

## 6. Model facts (for an "About the model" page)
- **Model:** logistic regression on 4 ratios. It was chosen over random forest, gradient boosting and SVM because it scores as well or better on the same inputs and can explain every warning. See `notebooks/FinSight_baseline_model.ipynb`, steps 11–16, and `notebooks/FinSight_model.ipynb`.
- **Data:** Taiwanese companies, 1999–2009, 6,819 companies of which 220 went bankrupt (UCI "Taiwanese Bankruptcy Prediction").
- **Scores (cross-validation, 15 runs):** ROC AUC 0.931, PR AUC 0.380, 86% of failures found among the riskiest 15% of companies.
- All of this is in `model.info()["metrics"]` and `artifacts/metrics/finsight_improved_metrics.json`.

## 7. Files

| File | What it is |
|---|---|
| `app/services/risk_model.py` | The model interface (the only file the dashboard imports) |
| `train_risk_model.py` | Retrains and saves the model, and prints its scores |
| `tests/test_risk_model.py` | Tests: run `python -m pytest tests/test_risk_model.py` |
| `notebooks/FinSight_model.ipynb` | How the model was built and evaluated |

The older `train_model.py`, `app/main.py` and `app/services/model_service.py` belong to the earlier FastAPI demo, which uses synthetic data. The dashboard doesn't need them.
