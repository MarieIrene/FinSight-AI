# FinSight AI: system architecture

FinSight AI has these parts. Each part only talks to its neighbour, through a clear interface.

```mermaid
flowchart LR
    U([Business owner / analyst]) -->|browser| D
    subgraph Frontend["Streamlit app"]
        D[Dashboard: HTML/CSS/JS<br/>app/dashboard/frontend]
        B[Bridge + adapter<br/>bridge.js, component.py, adapter.py]
        C[API client<br/>app/client.py]
    end
    subgraph Backend
        A[REST API - FastAPI<br/>app/risk_api.py]
        M[ML model + recommendations<br/>app/services/]
    end
    DB[(Database<br/>SQLite / PostgreSQL<br/>app/database.py)]
    D -->|"api('/api/predict', ...)"| B
    B --> C
    C -->|HTTP + JSON<br/>X-API-Key header| A
    A -->|Python call| M
    A -->|SQL via SQLAlchemy| DB
```

| Part | File | Job | Talks to |
|---|---|---|---|
| **Dashboard** (dashboard team) | `app/dashboard/frontend/` | Pages, forms, charts, report, history: the whole user interface | Bridge |
| **Bridge** | `frontend/bridge.js`, `app/dashboard/component.py` | Carries each page request to Python and the answer back, inside the Streamlit app | Adapter |
| **Adapter** | `app/dashboard/adapter.py` | Turns the page's `/api/...` requests into API calls and reshapes the answers for the page | API client |
| **API client** | `app/client.py` | Makes the HTTP calls to the API | REST API |
| **REST API (backend)** | `app/risk_api.py` | Checks input and the API key, runs the model, saves results | Model, database |
| **ML model** | `app/services/risk_model.py`, `recommendations.py` | Risk score, level, per-ratio impact, warning signs, action plan | (nothing) |
| **Database** | `app/database.py` | Stores every assessment (`assessments` table) | (nothing) |

The dashboard **never** loads the model or opens the database itself. So the same backend can later serve a mobile app or a bank's system, and the model can be updated without touching the dashboard.

## What happens when a user assesses a business

```mermaid
sequenceDiagram
    actor User
    participant D as Dashboard (+ bridge, client)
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

## Two ways to run the backend

`app/client.py` decides where the backend runs:

| Mode | When | How the dashboard reaches the API |
|---|---|---|
| **Embedded** | `FINSIGHT_API_URL` not set | The same FastAPI app (`app/risk_api.py`) runs inside the Streamlit process. The client calls it in memory, with the same requests and answers |
| **Remote** | `FINSIGHT_API_URL` set | HTTPS calls to the separately hosted backend (`Dockerfile.api`), with the API key in `X-API-Key` |

The sidebar shows which mode is active ("Backend: embedded" or "Backend: remote API"), and the status pill shows the model and database state from `GET /health`.

## Deployment for the live demo

```mermaid
flowchart LR
    B([Audience's browser]) --> S[Streamlit Community Cloud<br/>dashboard + embedded API + model]
    S -->|SQL over SSL| P[(Neon PostgreSQL)]
    S -.->|Option B: HTTPS + API key| R[Render web service<br/>Dockerfile.api]
    R -.-> P
```

Step-by-step, all on free plans: [deployment.md](deployment.md).

## Running everything locally

```bash
pip install -r requirements-dev.txt
streamlit run streamlit_app.py                 # embedded backend, SQLite file artifacts/finsight.db
```

Or with a separate backend:

```bash
uvicorn app.risk_api:app --port 8001           # terminal 1
set FINSIGHT_API_URL=http://localhost:8001     # terminal 2 (macOS/Linux: export ...)
streamlit run streamlit_app.py
```

With Docker, `docker compose up --build` starts the backend and a PostgreSQL database.

## How to show the communication in the live demo
1. **Backend docs** (Option B, or locally with a separate backend): open `/docs` on the backend. Every endpoint is listed and can be tried from the browser.
2. **Health:** `GET /health` shows the three parts are connected: `status: ok`, `model_loaded: true`, `database.connected: true`.
3. **Dashboard to model:** assess the example "Typical company that went bankrupt" in the dashboard. It comes back **High**, with its warning signs.
4. **Model to database:** open the dashboard's History page, or call `GET /v1/assessments`. The assessment just made is at the top with its id and time.
5. **Database to dashboard:** the overview KPIs (`GET /v1/stats`) go up by one after each assessment.
6. **Optional:** show the `assessments` table in the database provider's web console (Neon and Render both have one).
