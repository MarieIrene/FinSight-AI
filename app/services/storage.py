"""SQLite persistence for assessment history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app.utils.config import project_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    business_name TEXT NOT NULL,
    sector TEXT,
    period TEXT,
    probability REAL NOT NULL,
    risk_level TEXT NOT NULL,
    health_score REAL NOT NULL,
    inputs TEXT NOT NULL,
    result TEXT NOT NULL
);
"""


@contextmanager
def _connect():
    path = project_path("database")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def save_assessment(meta: dict, inputs: dict, result: dict) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO assessments (created_at, business_name, sector, period, probability,"
            " risk_level, health_score, inputs, result) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                meta.get("business_name") or "Unnamed business",
                meta.get("sector"),
                meta.get("period"),
                result["probability"],
                result["risk_level"],
                result["health_score"],
                json.dumps(inputs),
                json.dumps(result),
            ),
        )
        return int(cur.lastrowid)


def _row_to_dict(row: sqlite3.Row, full: bool = False) -> dict:
    data = {
        "id": row["id"],
        "created_at": row["created_at"],
        "business_name": row["business_name"],
        "sector": row["sector"],
        "period": row["period"],
        "probability": row["probability"],
        "risk_level": row["risk_level"],
        "health_score": row["health_score"],
        "inputs": json.loads(row["inputs"]),
    }
    if full:
        data["result"] = json.loads(row["result"])
    return data


def list_assessments(limit: int = 500, risk_level: str | None = None, search: str | None = None) -> list[dict]:
    sql = "SELECT * FROM assessments WHERE 1=1"
    params: list = []
    if risk_level:
        sql += " AND risk_level = ?"
        params.append(risk_level)
    if search:
        sql += " AND (business_name LIKE ? OR sector LIKE ?)"
        params += [f"%{search}%", f"%{search}%"]
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        return [_row_to_dict(r) for r in conn.execute(sql, params)]


def get_assessment(assessment_id: int) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        return _row_to_dict(row, full=True) if row else None


def delete_assessment(assessment_id: int) -> bool:
    with _connect() as conn:
        return conn.execute("DELETE FROM assessments WHERE id = ?", (assessment_id,)).rowcount > 0


def clear_assessments() -> int:
    with _connect() as conn:
        return conn.execute("DELETE FROM assessments").rowcount


def stats() -> dict:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT risk_level, COUNT(*) AS n, AVG(health_score) AS avg_score"
            " FROM assessments GROUP BY risk_level"
        ).fetchall()
        total = sum(r["n"] for r in rows)
        avg = conn.execute("SELECT AVG(health_score) FROM assessments").fetchone()[0]
        recent = [_row_to_dict(r) for r in conn.execute(
            "SELECT * FROM assessments ORDER BY id DESC LIMIT 6")]
        trend = [
            {"date": r["d"], "avg_score": round(r["s"], 1), "count": r["n"]}
            for r in conn.execute(
                "SELECT substr(created_at,1,10) AS d, AVG(health_score) AS s, COUNT(*) AS n"
                " FROM assessments GROUP BY d ORDER BY d DESC LIMIT 14"
            )
        ][::-1]
        sectors = [
            {"sector": r["sector"] or "Unspecified", "count": r["n"], "avg_score": round(r["s"], 1)}
            for r in conn.execute(
                "SELECT sector, COUNT(*) AS n, AVG(health_score) AS s FROM assessments"
                " GROUP BY sector ORDER BY n DESC LIMIT 8"
            )
        ]
    dist = {lvl: 0 for lvl in ("Low", "Medium", "High")}
    for r in rows:
        dist[r["risk_level"]] = r["n"]
    return {
        "total": total,
        "distribution": dist,
        "average_health_score": round(avg, 1) if avg is not None else None,
        "recent": recent,
        "trend": trend,
        "sectors": sectors,
    }
