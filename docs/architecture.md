# FinSight AI: system architecture

FinSight AI has four parts. Each part only talks to its neighbour, through a clear interface.

```mermaid
flowchart LR
    U([Business owner / analyst]) -->|browser| D
    subgraph Frontend
        D[Streamlit dashboard<br/>streamlit_app.py]
        C[API client<br/>app/client.py]
    end
    subgraph Backend
        A[REST API - FastAPI<br/>app/risk_api.py]
        M[ML model<br/>app/services/risk_model.py]
    end
    DB[(Database<br/>SQLite locally / PostgreSQL deployed<br/>app/database.py)]
    D --> C
    C -->|HTTP + JSON<br/>X-API-Key header| A
    A -->|Python call| M
    A -->|SQL via SQLAlchemy| DB
```

| Part | File | Job | Talks to | How |
|---|---|---|---|---|
| **Dashboard** | `streamlit_app.py` | Forms, results, charts, history pages | API client | Python call |
| **API client** | `app/client.py` | Turns each dashboard action into an HTTP request | REST API | HTTP + JSON |
| **REST API (backend)** | `app/risk_api.py` | Checks input and the API key, runs the model, saves results | Model, database | Python call, SQL |
| **ML model** | `app/services/risk_model.py` | Risk score, level, warning signs, advice | (nothing) | |
| **Database** | `app/database.py` | Stores every assessment (`assessments` table) | (nothing) | |

The dashboard **never** loads the model or opens the database itself. Everything goes through the API. So the same backend can later serve a mobile app or a bank's system, and the model can be updated without touching the dashboard.

## What happens when a user assesses a business

```mermaid
sequenceDiagram
    actor User
    participant D as Dashboard (Streamlit)
    participant A as REST API (FastAPI)
    participant M as ML model
    participant DB as Database
    User->>D: Enters the 4 ratios, clicks "Assess"
    D->>A: POST /v1/assess  {business_name, 4 ratios}
    A->>A: Validate input + API key
    A->>M: model.assess(ratios)
    M-->>A: risk_level, risk_score, warning_signs, advice
    A->>DB: INSERT INTO assessments (...)
    DB-->>A: new id
    A-->>D: 200 OK  {id, risk_level, warning_signs, ...}
    D-->>User: Shows "High risk" + reasons + advice
    User->>D: Opens "History"
    D->>A: GET /v1/assessments
    A->>DB: SELECT ... ORDER BY id DESC
    DB-->>A: rows
    A-->>D: {total, items}
```

## Dashboard pages and the API calls behind them

| Dashboard page | Client method | API endpoint | Uses |
|---|---|---|---|
| Status badge ("model ready, database connected") | `api.health()` | `GET /health` | API, model, database |
| Assess one business | `api.assess({...})` | `POST /v1/assess` | Model, then database |
| Try an example | `api.examples()` | `GET /v1/examples` | Model |
| Upload a CSV | `api.assess_csv(file)` | `POST /v1/assess/csv` | Model, then database |
| Download a CSV template | `api.template_csv()` | `GET /v1/template.csv` | Model |
| History (search, filter by level) | `api.assessments(...)` | `GET /v1/assessments` | Database |
| One saved assessment / delete it | `api.assessment(id)` / `api.delete_assessment(id)` | `GET`/`DELETE /v1/assessments/{id}` | Database |
| Overview KPIs (totals per level) | `api.stats()` | `GET /v1/stats` | Database |
| About the model | `api.model_info()` | `GET /v1/model` | Model |

## The database

One table, `assessments`, created automatically when the API starts:

| Column | Type | Meaning |
|---|---|---|
| `id` | integer, primary key | Assessment number |
| `created_at` | timestamp (UTC) | When it was made |
| `business_name` | text | Optional name sent by the dashboard |
| `source` | text | `single`, `batch` or `csv` |
| `net_income_to_assets`, `debt_ratio`, `cash_flow_to_assets`, `asset_turnover` | number | The 4 inputs |
| `risk_score`, `risk_level` | number, text | The model's answer |
| `warning_signs` | text (JSON list) | The reasons |
| `model_version` | text | Which model gave the answer |

`DATABASE_URL` chooses the database. If it's not set, a local SQLite file (`artifacts/finsight.db`) is used and nothing needs installing. When it is set to a PostgreSQL address, a real database server is used: this is what the deployed demo should use. The code is the same for both, through SQLAlchemy.

## Deployment for the live demo

```mermaid
flowchart LR
    B([Audience's browser]) --> S[Streamlit Community Cloud<br/>dashboard]
    S -->|HTTPS + API key| R[Render web service<br/>Docker image: Dockerfile.api]
    R -->|SSL| P[(Managed PostgreSQL<br/>Neon / Render / Supabase)]
```

| Part | Where | Steps |
|---|---|---|
| **Database** | A free managed PostgreSQL, e.g. Neon (neon.tech) or Render PostgreSQL | Create a database and copy its connection string (`postgresql://user:pass@host/db?sslmode=require`) |
| **Backend** | Render (render.com) → New → Web Service → this GitHub repo | Runtime: Docker. Dockerfile path: `Dockerfile.api`. Environment variables: `DATABASE_URL` = the connection string, `FINSIGHT_API_KEY` = a long random string. Check `https://<name>.onrender.com/health` shows `"database": {"connected": true, "type": "postgresql"}` |
| **Dashboard** | Streamlit Community Cloud (share.streamlit.io) → Create app → this repo → `streamlit_app.py` | In **Secrets**: `FINSIGHT_API_URL = "https://<name>.onrender.com"` and `FINSIGHT_API_KEY = "..."` (the same key) |

**Before the presentation:** free hosting puts the backend to sleep after about 15 minutes without traffic, and the first request then takes up to a minute. Open `/health` 5 minutes before you start.

## Running everything locally (no Docker)

```bash
pip install -r requirements-dev.txt
# Terminal 1: backend (SQLite database file is created automatically)
uvicorn app.risk_api:app --port 8000
# Terminal 2: dashboard
streamlit run streamlit_app.py           # it calls http://localhost:8000 by default
```

With Docker, `docker compose up --build` starts the PostgreSQL database and the backend together; the dashboard service is ready to uncomment in `docker-compose.yml`.

## How to show the communication in the live demo
1. **Backend docs:** open `https://<backend>/docs`. Every endpoint is listed and can be tried from the browser.
2. **Health:** `GET /health` shows the three parts are connected: `status: ok`, `model_loaded: true`, `database.connected: true`.
3. **Dashboard to model:** assess the example "Typical company that went bankrupt" in the dashboard. It comes back **High**, with its warning signs.
4. **Model to database:** open the dashboard's History page, or call `GET /v1/assessments`. The assessment just made is at the top with its id and time.
5. **Database to dashboard:** the overview KPIs (`GET /v1/stats`) go up by one after each assessment.
6. **Optional:** show the `assessments` table in the database provider's web console (Neon and Render both have one).
