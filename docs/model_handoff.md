# FinSight AI model: guide for the dashboard

How the dashboard uses the FinSight backend.
- **The dashboard:** the dashboard team's web app in `app/dashboard/frontend/` (`index.html`, `styles.css`, `app.js`). It runs full-screen inside the Streamlit app.
- **Its requests:** each `api("/api/...")` call in `app.js` is carried by `bridge.js` to Python. There `app/dashboard/adapter.py` answers it through `app/client.py`, which calls the REST API, which in turn uses the model and the database.
- **To change what a page shows:** edit `app.js` and, if it needs new data, the matching method in `adapter.py`.

The sections below describe the client and the API that the adapter uses. See `docs/architecture.md` for the full picture, and `docs/deployment.md` to put it online.

## 1. Setup (local)

```bash
pip install -r requirements-dev.txt
streamlit run streamlit_app.py            # dashboard + embedded backend (local SQLite database)
# or a separate backend: uvicorn app.risk_api:app --port 8001, then FINSIGHT_API_URL=http://localhost:8001
```

With a separate backend, its interactive docs are at http://localhost:8001/docs, where you can try every endpoint in the browser.

## 2. Call the backend from Streamlit

```python
import streamlit as st
from app.client import FinSightClient, ApiError

@st.cache_resource                          # one client for the whole app
def get_api():
    return FinSightClient()                 # FINSIGHT_API_URL set: remote backend; not set: embedded backend

api = get_api()

try:
    report = api.assess({
        "business_name": "Example Ltd",
        "net_income_to_assets": 0.78,
        "debt_ratio": 0.20,
        "cash_flow_to_assets": 0.63,
        "asset_turnover": 0.03,
    })                                      # saved in the database; report["id"] is its id
except ApiError as e:                       # bad input (e.status == 422) or backend unreachable (e.status == 0)
    st.error(str(e))
```

| Client method | Use it for | Returns |
|---|---|---|
| `api.health()` | A status badge | `{"status", "model_loaded", "model_version", "database": {"connected", "type"}}` |
| `api.assess(record)` | One business (a form) | The full report (section 4) plus `id` and `business_name` |
| `api.assess_csv(uploaded.getvalue(), uploaded.name)` | CSV upload | `count`, `levels` (counts per level), `results` (one row per business) |
| `api.assessments(limit, offset, risk_level, search)` | History page | `{"total", "items": [...]}`, newest first |
| `api.assessment(id)`, `api.delete_assessment(id)` | Detail and delete | One saved assessment |
| `api.stats()` | Overview KPIs | `total_assessments`, `by_level`, `average_risk_score`, `last_assessment_at` |
| `api.model_info()` | "About the model" page | Version, inputs with ranges and typical values, cut-offs, scores, disclaimer |
| `api.examples()` | "Try an example" buttons | `{"Typical healthy company": {...}, "Typical company that went bankrupt": {...}}` |
| `api.template_csv()` | "Download template" button | CSV text |

Pass `save=False` to `assess` or `assess_csv` for a "what if" view that shouldn't be stored.

**Deployed (Streamlit Community Cloud):** put the backend address and key in the app's **Secrets**: `FINSIGHT_API_URL = "https://..."` and `FINSIGHT_API_KEY = "..."`. Streamlit exposes them as environment variables, so `FinSightClient()` picks them up. Locally you can put them in `.streamlit/secrets.toml` (ignored by Git).

## 2b. API reference
The client above wraps these endpoints. Other apps can call them directly.

**Start the backend:** `uvicorn app.risk_api:app --port 8001`, or `docker compose up --build` for the backend plus a PostgreSQL database.

Interactive docs, where you can try every endpoint: http://localhost:8001/docs (or wherever the backend runs)

| Method | Endpoint | Body / query | Returns |
|---|---|---|---|
| GET | `/health` | | `status`, `model_loaded`, `model_version`, `database: {connected, type}` (never needs a key) |
| GET | `/v1/model` | | Version, inputs with ranges and typical values, cut-offs, scores, disclaimer |
| GET | `/v1/examples` | | The example businesses |
| GET | `/v1/template.csv` | | CSV template for uploads |
| POST | `/v1/assess` | JSON: the 4 ratios, plus optional `business_name`. Query `save` (default true) | The report from section 4, plus `id` and `business_name` |
| POST | `/v1/assess/batch` | JSON: `{"businesses": [ {...}, {...} ]}`. Query `save` | `count`, `levels`, `results` (each with its `id`) |
| POST | `/v1/assess/csv` | Form upload, field `file` (a .csv). Query `save`, `output=json\|csv` | Same as batch, or a CSV file |
| GET | `/v1/assessments` | Query `limit`, `offset`, `risk_level`, `search` | `{"total", "items"}`, newest first |
| GET / DELETE | `/v1/assessments/{id}` | | One saved assessment / delete it |
| DELETE | `/v1/assessments?confirm=true` | | Deletes every saved assessment |
| GET | `/v1/stats` | | `total_assessments`, `by_level`, `average_risk_score`, `last_assessment_at` |

**Errors:**

| Code | Meaning |
|---|---|
| 422 | Missing or non-numeric ratio; the message says which |
| 400 | Not a CSV, or the CSV is empty or unreadable |
| 413 | More than 5,000 rows, or a file over 10 MB |
| 401 | Wrong or missing API key (only when a key is set) |
| 404 | No saved assessment with that id |

**From the command line:**

```bash
curl -X POST http://localhost:8001/v1/assess -H "Content-Type: application/json" \
     -d '{"net_income_to_assets":0.78,"debt_ratio":0.20,"cash_flow_to_assets":0.63,"asset_turnover":0.03}'
```

**Settings** (environment variables, or a `.env` file next to `docker-compose.yml`):

| Variable | Default | Effect |
|---|---|---|
| `DATABASE_URL` | SQLite file `artifacts/finsight.db` | Database connection, e.g. `postgresql://user:pass@host:5432/finsight` |
| `FINSIGHT_API_KEY` | not set (open) | If set, every `/v1` call must send it in the `X-API-Key` header. Set it whenever the API is on the internet |
| `FINSIGHT_CORS_ORIGINS` | not set | Comma-separated website addresses allowed to call the API from a browser. Not needed when Streamlit calls the API from its server side |
| `FINSIGHT_MAX_BATCH` | 5000 | Maximum businesses per batch request |
| `PORT` | 8000 | Port inside the container (hosting platforms set this) |

**Deploying:** see `docs/architecture.md` (managed PostgreSQL + Render for the backend + Streamlit Community Cloud for the dashboard). The backend image trains the model while it is built, so the model file always matches the libraries inside it.

## 3. Inputs: 4 ratios

| Key | Label to show | What it means | Typical healthy | Typical failed | Allowed range |
|---|---|---|---|---|---|
| `net_income_to_assets` | Net income / total assets | Profit left after all costs and interest, per franc owned | 0.811 | 0.766 | 0.680 – 0.888 |
| `debt_ratio` | Debt ratio | Share of what the business owns paid for with debt | 0.109 | 0.187 | 0.014 – 0.239 |
| `cash_flow_to_assets` | Cash flow / total assets | Cash generated per franc owned | 0.646 | 0.639 | 0.524 – 0.806 |
| `asset_turnover` | Revenue / total assets | Sales per franc owned | 0.121 | 0.084 | 0.009 – 0.523 |

Take the exact numbers from `api.model_info()["inputs"]` (`min`, `max`, `healthy_median`, `failed_median`) instead of copying this table. They are useful as slider limits and default values.

**Important: the values use the dataset's own scale.** The Taiwanese dataset publishes every ratio on a 0–1 scale, so a "debt ratio" of 0.20 here is high, even though a real debt ratio of 0.20 would be low. Do **not** compute ratios from raw money amounts (revenue, debt in francs...) and feed them in: the risk levels would be wrong. Inputs should be entered on this scale, uploaded in this format, or started from the examples. Showing each value's `percentile` (see below) helps users understand where a business stands.

CSV uploads may use either the short keys above or the original dataset column names (`Net Income to Total Assets`, `Debt ratio %`, `Cash Flow to Total Assets`, `Total Asset Turnover`). Any extra columns, such as `business_name`, are kept in the output.

## 4. Output of `assess()` (the report)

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
- **Don't hard-code the cut-offs, examples or scores.** Read them from `api.model_info()`, so the dashboard stays correct if the model is retrained.
- **Show the result with its reasons.** A level without `warning_signs` and `advice` is far less useful to a business owner.

## 6. Model facts (for an "About the model" page)
- **Model:** logistic regression on 4 ratios. It was chosen over random forest, gradient boosting and SVM because it scores as well or better on the same inputs and can explain every warning. See `notebooks/FinSight_baseline_model.ipynb`, steps 11–16, and `notebooks/FinSight_model.ipynb`.
- **Data:** Taiwanese companies, 1999–2009, 6,819 companies of which 220 went bankrupt (UCI "Taiwanese Bankruptcy Prediction").
- **Scores (cross-validation, 15 runs):** ROC AUC 0.931, PR AUC 0.380, 86% of failures found among the riskiest 15% of companies.
- All of this is in `api.model_info()["metrics"]` and `artifacts/metrics/finsight_improved_metrics.json`.

## 7. Files

| File | What it is |
|---|---|
| `app/client.py` | **The only file the dashboard imports**: talks to the backend |
| `app/risk_api.py` | The backend REST API (FastAPI) |
| `app/database.py` | Database access (SQLite locally, PostgreSQL deployed) |
| `app/services/risk_model.py` | The ML model, used by the backend |
| `train_risk_model.py` | Retrains and saves the model, and prints its scores |
| `Dockerfile.api`, `docker-compose.yml`, `requirements-api.txt` | Backend image and the local multi-container setup |
| `tests/` | Tests for the model, API, database and client: run `python -m pytest` |
| `docs/architecture.md` | How the parts communicate, and how to deploy them |
| `notebooks/FinSight_model.ipynb` | How the model was built and evaluated |

The dashboard only needs `app/client.py`. Deployment (database, backend, dashboard) is described in `docs/architecture.md`.
