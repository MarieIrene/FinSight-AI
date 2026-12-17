# Deploying FinSight AI for free

Everything below uses free plans. Two ways to go live:

| | **Option A: one app (recommended for the demo)** | **Option B: separate backend** |
|---|---|---|
| Dashboard | Streamlit Community Cloud | Streamlit Community Cloud |
| Backend (API + model) | Runs inside the Streamlit app ("embedded") | Render web service (Docker) |
| Database | Neon PostgreSQL (or SQLite inside the app) | Neon PostgreSQL |
| Pieces to manage | 1 (+ database) | 3 |
| Cold start | About 1 minute after 12 hours without visitors | Dashboard as A; backend about 1 minute after 15 minutes idle |

The dashboard → client → API → model / database path is the same code in both. In Option A the API runs in-process instead of over the internet.

---

## Before you start
1. The code must be on GitHub (the `improved-model` branch of `MarieIrene/FinSight-AI`, or `main` once it is merged). It must include `streamlit_app.py`, `app/`, `data/processed/data_clean.csv`, `requirements.txt` and `.streamlit/config.toml`.
2. Create free accounts, signing in with GitHub:
   - https://share.streamlit.io for the dashboard;
   - https://neon.tech for the database;
   - https://render.com, only for Option B.

## Step 1: the database (Neon, free, no card)
1. In Neon, click **New project** and choose a name (e.g. `finsight`) and the region closest to you.
2. On the project dashboard, click **Connect** and copy the connection string. It looks like:
   `postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`
3. Keep it private: it is a password. The `assessments` table is created automatically the first time the app starts.

> Skipping Neon: without `DATABASE_URL` the app uses a SQLite file inside the Streamlit container. It works, but the saved history is **wiped whenever the app restarts or goes to sleep**. For a live demo, Neon is safer.

## Step 2 (Option A): deploy the app on Streamlit Community Cloud
1. Go to https://share.streamlit.io and click **Create app**, then **Deploy a public app from GitHub**.
2. Fill in:
   - **Repository:** `MarieIrene/FinSight-AI`
   - **Branch:** `improved-model` (or `main` after the pull request is merged)
   - **Main file path:** `streamlit_app.py`
   - **App URL:** pick a name, e.g. `finsight-ai` gives `https://finsight-ai.streamlit.app`
3. Open **Advanced settings**:
   - **Python version:** 3.12
   - **Secrets:** paste the following (the whole connection string from Step 1 goes between the quotes):
     ```toml
     DATABASE_URL = "postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require"
     ```
4. Click **Deploy**. The first build installs the packages (a few minutes). On first start the app trains the model from `data_clean.csv` (a few seconds).
5. Check the status pill at the top right of any page. It should read **"AI model online · postgresql database connected"**, and the sidebar should say **Backend: embedded**.

Secrets can be changed later: on share.streamlit.io, open the app's **⋮** menu, then **Settings**, then **Secrets**. The app restarts by itself.

## Step 2 (Option B): separate backend on Render, then the dashboard
1. **Backend.** In Render, click **New**, then **Web Service**, and connect the GitHub repo.
   - **Language / Runtime:** Docker
   - **Dockerfile path:** `./Dockerfile.api`
   - **Instance type:** Free
   - **Environment variables:**
     - `DATABASE_URL` = the Neon connection string
     - `FINSIGHT_API_KEY` = a long random string, e.g. made with `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   - Click **Deploy**. When it is live, open `https://<your-service>.onrender.com/health`. It must show `"status": "ok"` and `"database": {"connected": true, "type": "postgresql"}`. The API docs are at `/docs`.
2. **Dashboard.** Deploy on Streamlit Community Cloud as in Option A, but with these **Secrets**:
   ```toml
   FINSIGHT_API_URL = "https://<your-service>.onrender.com"
   FINSIGHT_API_KEY = "the same random string as on Render"
   ```
   The sidebar then shows **Backend: remote API**.

Render's free plan normally does not ask for a card. If it asks for one to verify your account, you can use Option A instead, which needs no card anywhere.

## Step 3: put demo data in
The database starts empty. To fill the dashboard for the demo:
1. Open the app, then **Batch Analysis**.
2. Upload `data/demo/demo_businesses.csv` (download it from the GitHub repo). Keep **Save results to assessment history** ticked, then click **Analyse file**.

This adds 15 businesses (8 Low, 3 Medium, 4 High). Their ratios are real companies the model never saw during training; the names are made up. The Dashboard and Assessment History pages now have content.

## Step 4: before the presentation
- **Wake everything up 10 minutes before:** open the app URL, and for Option B also `/health` on Render. Free apps sleep when unused: Streamlit after 12 hours, Render after 15 minutes. Neon wakes within a second.
- **Run through the demo once:**
  1. Dashboard
  2. Risk Assessment: the **Distressed** example, then **Predict**
  3. **Try what-if scenarios**: lower the debt ratio
  4. Assessment History: **View report**
  5. Model Insights
- **Updating the app:** push to the branch on GitHub. Streamlit Cloud redeploys automatically within a minute or two.

## If something goes wrong

| What you see | Fix |
|---|---|
| "The dashboard cannot reach the backend" | Option B: the Render service is asleep or `FINSIGHT_API_URL` is wrong. Open `/health` on Render, wait a minute, refresh |
| Status pill says "database offline" | Check `DATABASE_URL` in Secrets (whole string, inside quotes, `?sslmode=require` at the end) |
| 401 errors | `FINSIGHT_API_KEY` differs between Render and the Streamlit Secrets |
| App build fails on Streamlit Cloud | Open **Manage app** (bottom right) to read the log; check the Python version is 3.12 |
| History is empty after a restart | You are on SQLite (no `DATABASE_URL`). Add the Neon connection string |
