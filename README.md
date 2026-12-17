# FinSight AI: Business Failure Early Warning

FinSight AI flags businesses at risk of failure from 4 financial ratios. It returns a risk level (**Low / Medium / High**), the warning signs behind it and an action plan. The model is a logistic regression trained on the Taiwanese Bankruptcy Prediction dataset (UCI). It was chosen over random forest, gradient boosting and SVM because it scores as well or better on the same inputs and can explain every warning.

## How it works

```
Streamlit dashboard --(app/client.py, HTTP/JSON)--> REST API (FastAPI) --> ML model
                                                                       --> Database (SQLite / PostgreSQL)
```

The dashboard never touches the model or the database directly: everything goes through the API. The API can run as a separate server, or embedded inside the Streamlit app for a single free deployment. See [docs/architecture.md](docs/architecture.md).

**Dashboard pages:** Dashboard (overview KPIs, trend, risk distribution, sectors) · Risk Assessment · What-If Simulator · Batch Analysis (CSV) · Assessment History · Model Insights.

## Project structure

```text
FinSight-AI/
├── streamlit_app.py             # Dashboard entry point (navigation)
├── app/
│   ├── dashboard/               # Dashboard: styles.css, ui.py (components), views/ (the 6 pages)
│   ├── client.py                # Dashboard -> API client (remote or embedded backend)
│   ├── risk_api.py              # Backend: REST API (FastAPI)
│   ├── database.py              # Backend: database access (SQLAlchemy)
│   └── services/risk_model.py   # Backend: the ML model (train, load, assess, explain)
├── .streamlit/config.toml       # Dashboard theme
├── data/
│   ├── raw/                     # Original UCI data (not in Git; see docs/data_dictionary.md)
│   ├── processed/data_clean.csv # Cleaned data the model is trained on
│   └── demo/demo_businesses.csv # 15 sample businesses to upload in the demo
├── docs/                        # architecture, deployment, data dictionary, model guide
├── notebooks/                   # 1. cleaning, 2. baseline + model comparison, 3. final model
├── tests/                       # Tests: model, API, database, client, dashboard
├── train_risk_model.py          # Retrains and saves the model
├── requirements.txt             # The app (Streamlit Cloud installs this)
├── requirements-api.txt         # The separate backend image
├── requirements-dev.txt         # Everything, plus notebooks and tests
├── Dockerfile.api, docker-compose.yml   # Backend as a Docker image (+ PostgreSQL locally)
└── artifacts/                   # Generated model, metrics and local database (not in Git)
```

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt

streamlit run streamlit_app.py      # the app, with the backend embedded: http://localhost:8501
python -m pytest                    # tests
```

To run the backend as a separate server instead:

```bash
uvicorn app.risk_api:app --port 8001          # terminal 1: API docs at http://localhost:8001/docs
set FINSIGHT_API_URL=http://localhost:8001    # terminal 2 (macOS/Linux: export ...)
streamlit run streamlit_app.py
```

## Deploy it (free)
Streamlit Community Cloud for the app plus a free Neon PostgreSQL database; optionally the backend on Render. Step-by-step instructions: [docs/deployment.md](docs/deployment.md).

## Limitations
- The ratios use the dataset's 0–1 scale, not raw ratios computed from a business's accounts.
- The data has no dates. The model is an early warning ("these accounts look like those of failed companies"), not a forecast of failure within a set time.
- The data comes from Taiwanese listed companies, 1999–2009. Check the model on local businesses before relying on it.
