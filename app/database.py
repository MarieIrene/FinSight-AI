"""FinSight AI database: stores every assessment the API makes.

The connection comes from the ``DATABASE_URL`` environment variable:

* not set (default): a SQLite file, ``artifacts/finsight.db``. Nothing to install; good for local runs.
* ``postgresql+psycopg://user:password@host:5432/dbname``: a PostgreSQL server, for the deployed
  demo (Render, Neon, Supabase...). Install ``psycopg[binary]``.

The table is created automatically on start-up.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import (DateTime, Float, Integer, String, Text, create_engine, delete, func, inspect,
                        or_, select, text)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = f"sqlite:///{(PROJECT_ROOT / 'artifacts' / 'finsight.db').as_posix()}"


def health_score(risk_score: float | None) -> float | None:
    """0-100, higher = healthier (100 = no warning signal). Shown on the dashboard."""
    return None if risk_score is None else round((1 - float(risk_score)) * 100, 1)


def _utc(dt: datetime | None) -> datetime | None:
    """SQLite gives back naive datetimes; everything is stored in UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


class Base(DeclarativeBase):
    pass


class Assessment(Base):
    """One business assessed by the model."""

    __tablename__ = "assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    business_name: Mapped[str | None] = mapped_column(String(120), index=True)
    sector: Mapped[str | None] = mapped_column(String(60), nullable=True)
    period: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source: Mapped[str] = mapped_column(String(10))  # "single", "batch" or "csv"
    net_income_to_assets: Mapped[float] = mapped_column(Float)
    debt_ratio: Mapped[float] = mapped_column(Float)
    cash_flow_to_assets: Mapped[float] = mapped_column(Float)
    asset_turnover: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[float] = mapped_column(Float)
    risk_level: Mapped[str] = mapped_column(String(10), index=True)
    warning_signs: Mapped[str] = mapped_column(Text)  # JSON list of sentences
    model_version: Mapped[str] = mapped_column(String(40))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "created_at": _utc(self.created_at).isoformat() if self.created_at else None,
            "business_name": self.business_name,
            "sector": self.sector,
            "period": self.period,
            "source": self.source,
            "ratios": {
                "net_income_to_assets": self.net_income_to_assets,
                "debt_ratio": self.debt_ratio,
                "cash_flow_to_assets": self.cash_flow_to_assets,
                "asset_turnover": self.asset_turnover,
            },
            "risk_score": self.risk_score,
            "health_score": health_score(self.risk_score),
            "risk_level": self.risk_level,
            "warning_signs": json.loads(self.warning_signs or "[]"),
            "model_version": self.model_version,
        }


class Database:
    """Connection plus the few operations the API needs."""

    def __init__(self, url: str | None = None):
        self.url = url or os.getenv("DATABASE_URL") or DEFAULT_URL
        if self.url.startswith("postgres://"):  # some hosts give this older form
            self.url = "postgresql+psycopg://" + self.url[len("postgres://"):]
        elif self.url.startswith("postgresql://"):
            self.url = "postgresql+psycopg://" + self.url[len("postgresql://"):]
        if self.url.startswith("sqlite:///"):
            Path(self.url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(self.url, pool_pre_ping=True)
        self._session = sessionmaker(self.engine, expire_on_commit=False)

    @property
    def kind(self) -> str:
        return self.engine.dialect.name  # "sqlite" or "postgresql"

    def init(self) -> None:
        """Create the table, and add columns that older versions of the table did not have."""
        Base.metadata.create_all(self.engine)
        existing = {c["name"] for c in inspect(self.engine).get_columns("assessments")}
        added = {"sector": "VARCHAR(60)", "period": "VARCHAR(30)"}
        with self.engine.begin() as conn:
            for name, sql_type in added.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE assessments ADD COLUMN {name} {sql_type}"))

    def ping(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    # ---- write
    def save(self, rows: Iterable[dict[str, Any]], source: str, model_version: str) -> list[int]:
        """Save assessments. Each row needs business_name (optional), the 4 ratios,
        risk_score, risk_level and warning_signs (list). Returns the new ids."""
        now = datetime.now(timezone.utc)
        records = [
            Assessment(
                created_at=now,
                business_name=(r.get("business_name") or None),
                sector=(r.get("sector") or None),
                period=(r.get("period") or None),
                source=source,
                net_income_to_assets=float(r["net_income_to_assets"]),
                debt_ratio=float(r["debt_ratio"]),
                cash_flow_to_assets=float(r["cash_flow_to_assets"]),
                asset_turnover=float(r["asset_turnover"]),
                risk_score=float(r["risk_score"]),
                risk_level=r["risk_level"],
                warning_signs=json.dumps(list(r.get("warning_signs") or [])),
                model_version=model_version,
            )
            for r in rows
        ]
        with self._session.begin() as s:
            s.add_all(records)
            s.flush()
            return [a.id for a in records]

    def delete(self, assessment_id: int) -> bool:
        with self._session.begin() as s:
            return s.execute(delete(Assessment).where(Assessment.id == assessment_id)).rowcount > 0

    def clear(self) -> int:
        with self._session.begin() as s:
            return s.execute(delete(Assessment)).rowcount

    # ---- read
    def get(self, assessment_id: int) -> dict[str, Any] | None:
        with Session(self.engine) as s:
            a = s.get(Assessment, assessment_id)
            return a.to_dict() if a else None

    def list(self, limit: int = 50, offset: int = 0, risk_level: str | None = None,
             search: str | None = None) -> dict[str, Any]:
        query = select(Assessment)
        if risk_level:
            query = query.where(Assessment.risk_level == risk_level)
        if search:
            pattern = f"%{search}%"
            query = query.where(or_(Assessment.business_name.ilike(pattern), Assessment.sector.ilike(pattern)))
        with Session(self.engine) as s:
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            rows = s.scalars(query.order_by(Assessment.id.desc()).limit(limit).offset(offset)).all()
            return {"total": total, "items": [a.to_dict() for a in rows]}

    def stats(self, trend_days: int = 14, recent: int = 6) -> dict[str, Any]:
        """Everything the dashboard overview shows."""
        day = func.date(Assessment.created_at)
        with Session(self.engine) as s:
            total = s.scalar(select(func.count(Assessment.id))) or 0
            by_level = dict(s.execute(select(Assessment.risk_level, func.count()).group_by(Assessment.risk_level)).all())
            avg = s.scalar(select(func.avg(Assessment.risk_score)))
            last = s.scalar(select(func.max(Assessment.created_at)))
            trend_rows = s.execute(
                select(day, func.avg(Assessment.risk_score), func.count()).group_by(day).order_by(day.desc()).limit(trend_days)
            ).all()
            sector_rows = s.execute(
                select(Assessment.sector, func.count(), func.avg(Assessment.risk_score))
                .group_by(Assessment.sector).order_by(func.count().desc())
            ).all()
            latest = s.scalars(select(Assessment).order_by(Assessment.id.desc()).limit(recent)).all()
            recent_items = [a.to_dict() for a in latest]
        return {
            "total_assessments": total,
            "by_level": {lvl: int(by_level.get(lvl, 0)) for lvl in ("Low", "Medium", "High")},
            "average_risk_score": round(float(avg), 4) if avg is not None else None,
            "average_health_score": health_score(avg) if avg is not None else None,
            "last_assessment_at": _utc(last).isoformat() if last else None,
            "trend": [{"date": str(d), "average_health_score": health_score(a), "count": int(n)}
                      for d, a, n in reversed(trend_rows)],
            "sectors": [{"sector": sec or "Not specified", "count": int(n), "average_health_score": health_score(a)}
                        for sec, n, a in sector_rows],
            "recent": recent_items,
        }
