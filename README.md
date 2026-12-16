# FinSight AI

FinSight AI is a starter project for exploring business financial data and predicting financial distress risk. It is organized for a Python and Streamlit workflow, following the supplied screenshot's top-level `app`, `artifacts`, and `tests` layout.

## Project structure

```text
FinSight-AI/
├── .github/workflows/       # CI workflow definitions
├── app/                     # FastAPI backend (main.py) and web dashboard
│   ├── components/          # Frontend: index.html, styles.css, app.js
│   ├── services/            # Prediction, recommendations, storage
│   └── utils/               # Shared helpers
├── artifacts/               # Generated model and evaluation outputs
│   ├── figures/
│   ├── metrics/
│   └── models/
├── configs/                 # Project and model configuration
├── data/
│   ├── external/            # Third-party data, kept out of version control
│   ├── interim/             # Intermediate transformed data
│   ├── processed/           # Model-ready data
│   └── raw/                 # Original input data, kept out of version control
├── docs/                    # Project and data documentation
├── notebooks/               # Exploratory analysis notebooks
├── tests/                   # Automated tests
├── .env.example             # Environment variable template
├── .gitignore
├── Dockerfile
├── requirements.txt
├── streamlit_app.py         # Streamlit entry point
└── train_model.py           # Model training entry point
```

## Getting started (web dashboard + API)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python train_model.py             # trains the model -> artifacts/models, artifacts/metrics
uvicorn app.main:app --reload     # starts backend + dashboard
```

Open http://127.0.0.1:8000 for the dashboard and http://127.0.0.1:8000/docs for the interactive API docs.
Run the tests with `python -m pytest -q`.

### Dashboard features

- **Dashboard**: KPIs, risk distribution (Low/Medium/High), health-score trend, recent assessments, sector breakdown.
- **Risk Assessment**: enter revenue, operating expenses, debt, assets, cash flow and net profit. Debt-to-asset ratio and ROA are calculated live. You get the risk level (green = Low, yellow = Medium, red = High), the distress probability, the indicators driving the risk, and a tailored action plan.
- **What-If Simulator**: move sliders (e.g. cut expenses by 10%) and see how the risk would change.
- **Batch Analysis**: upload a CSV to screen many businesses at once (template provided).
- **Assessment History**: search, filter, view full reports, export to CSV, delete.
- **Model Insights**: accuracy, ROC AUC, confusion matrix, ROC curve, feature importance, risk thresholds.

### API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Backend and model status |
| GET | `/api/model` | Model info and evaluation metrics |
| POST | `/api/predict?save=true` | Predict risk for one business |
| POST | `/api/predict/batch` | Predict risk for a CSV upload |
| GET | `/api/template.csv` | CSV template |
| GET/DELETE | `/api/assessments[/{id}]` | History |
| GET | `/api/stats` | Dashboard statistics |

### Data

If no labelled dataset is found in `data/raw/`, `train_model.py` trains on **synthetic demo data** so the system works end to end. To use real data, put a CSV in `data/raw/` with the columns `annual_revenue, operating_expenses, total_debt, total_assets, cash_flow, net_profit` and a 0/1 target column named `distressed` (or `bankrupt`/`failed`), then re-run `python train_model.py`. Do not commit private or licensed financial data; generated files under `artifacts/` are ignored by Git by default.
