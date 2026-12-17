# FinSight AI: Business Failure Early Warning

FinSight AI flags businesses at risk of failure from 4 financial ratios. It returns a risk level (**Low / Medium / High**), the warning signs behind it and advice on what to fix. The model is a logistic regression trained on the Taiwanese Bankruptcy Prediction dataset (UCI). It was chosen over random forest, gradient boosting and SVM because it scores as well or better on the same inputs and can explain every warning.

## How it works

```
Streamlit dashboard --(app/client.py, HTTP/JSON)--> REST API (FastAPI) --> ML model
                                                                       --> Database (SQLite / PostgreSQL)
```

The dashboard never touches the model or the database directly: everything goes through the API. See [docs/architecture.md](docs/architecture.md) for diagrams, the request flow and deployment.

## Project structure

```text
FinSight-AI/
├── app/
│   ├── client.py                # Dashboard -> API client
│   ├── risk_api.py              # Backend: REST API (FastAPI)
│   ├── database.py              # Backend: database access (SQLAlchemy)
│   └── services/risk_model.py   # Backend: the ML model (train, load, assess, explain)
├── data/
│   ├── raw/                     # Original UCI data (not in Git; see docs/data_dictionary.md)
│   └── processed/data_clean.csv # Cleaned data the model is trained on
├── docs/
│   ├── architecture.md          # Components, communication, deployment
│   ├── data_dictionary.md       # Dataset, target and model inputs
│   └── model_handoff.md         # Guide for the dashboard developer
├── notebooks/
│   ├── FinSight_data_cleaning.ipynb   # 1. Cleaning
│   ├── FinSight_baseline_model.ipynb  # 2. Baseline + comparison with 3 other models
│   └── FinSight_model.ipynb           # 3. The improved, final model
├── tests/                       # Tests: model, API, database, client
├── streamlit_app.py             # The Streamlit dashboard (entry point)
├── train_risk_model.py          # Retrains and saves the model
├── requirements.txt             # Dashboard (Streamlit Cloud)
├── requirements-api.txt         # Backend
├── requirements-dev.txt         # Everything, plus notebooks and tests
├── Dockerfile.api               # Backend image
├── docker-compose.yml           # Backend + PostgreSQL (+ dashboard) on one machine
└── artifacts/                   # Generated model, metrics and local database (not in Git)
```

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt

uvicorn app.risk_api:app --port 8000   # terminal 1: backend, http://localhost:8000/docs
streamlit run streamlit_app.py         # terminal 2: dashboard, http://localhost:8501

python -m pytest                       # tests
```

With Docker: `docker compose up --build` starts the backend and a PostgreSQL database.

## Deploy the live demo

| Part | Where |
|---|---|
| Database | A managed PostgreSQL (Neon, Render or Supabase), free tier |
| Backend | Render web service built from `Dockerfile.api`, with `DATABASE_URL` and `FINSIGHT_API_KEY` set |
| Dashboard | Streamlit Community Cloud, `streamlit_app.py`, with `FINSIGHT_API_URL` and `FINSIGHT_API_KEY` in Secrets |

Step-by-step instructions are in [docs/architecture.md](docs/architecture.md#deployment-for-the-live-demo).

## Limitations
- The ratios use the dataset's 0–1 scale, not raw ratios computed from a business's accounts.
- The data has no dates. The model is an early warning ("these accounts look like those of failed companies"), not a forecast of failure within a set time.
- The data comes from Taiwanese listed companies, 1999–2009. Check the model on local businesses before relying on it.
