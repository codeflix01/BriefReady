"""SQLAlchemy 2.0 database engine, session management, and initialization."""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND_ROOT, get_settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(raw_url: str) -> str:
    """Normalize managed PostgreSQL URLs (Neon, Supabase, Render) to SQLAlchemy psycopg v3 dialect."""
    url = (raw_url or "").strip()
    if url == "sqlite:///./briefready_dev.db":
        return f"sqlite:///{(BACKEND_ROOT / 'briefready_dev.db').as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    if url.startswith("postgresql+psycopg2://"):
        return "postgresql+psycopg://" + url[len("postgresql+psycopg2://") :]
    return url


def _build_engine():
    settings = get_settings()
    url = normalize_database_url(settings.database_url)
    connect_args = {}
    engine_kwargs: dict = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False, "timeout": 30}
    else:
        # Cloud serverless PostgreSQL (Neon/Supabase/Render) benefits from periodic pool recycle
        engine_kwargs["pool_recycle"] = 300
    engine = create_engine(
        url,
        connect_args=connect_args,
        **engine_kwargs,
    )
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=15000;")
            cursor.close()
    return engine


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create tables if they do not exist (Alembic migrations are also provided)."""
    from app.models import entities  # noqa: F401

    if engine.url.drivername.startswith("sqlite"):
        try:
            with engine.connect() as conn:
                conn.execute(text("PRAGMA journal_mode=WAL"))
                conn.commit()
        except Exception:
            pass
    else:
        try:
            with engine.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                conn.commit()
        except Exception:
            pass
    Base.metadata.create_all(bind=engine)

    # Ensure additive V3 columns exist on pre-existing local SQLite dev databases
    if engine.url.drivername.startswith("sqlite"):
        additive_cols = [
            ("analysis_runs", "stage_modes", "JSON NOT NULL DEFAULT '{}'"),
            ("analysis_runs", "critic_summary", "JSON NOT NULL DEFAULT '{}'"),
            ("analysis_runs", "domain_profile", "JSON NOT NULL DEFAULT '{}'"),
            ("requirements", "priority_source", "VARCHAR(32) NOT NULL DEFAULT 'ai_suggested'"),
            ("requirements", "priority_justification", "TEXT"),
            ("requirements", "verification_label", "VARCHAR(48) NOT NULL DEFAULT 'Needs review'"),
            ("clarification_questions", "decision_id", "VARCHAR(80) NOT NULL DEFAULT ''"),
            ("clarification_questions", "priority_justification", "TEXT"),
            ("clarification_questions", "affected_deliverables", "JSON NOT NULL DEFAULT '[]'"),
            ("clarification_questions", "related_requirement_ids", "JSON NOT NULL DEFAULT '[]'"),
            ("clarification_questions", "generation_mode", "VARCHAR(48) NOT NULL DEFAULT 'deterministic_fallback'"),
            ("tasks", "estimated_effort", "VARCHAR(64)"),
            ("tasks", "assumptions", "JSON NOT NULL DEFAULT '[]'"),
        ]
        try:
            with engine.connect() as conn:
                for tbl, col, col_def in additive_cols:
                    existing = {r[1] for r in conn.execute(text(f"PRAGMA table_info({tbl})")).fetchall()}
                    if col not in existing:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}"))
                conn.commit()
        except Exception:
            pass


def set_pg_tenant_context(db: Session, user_id: str | None, role: str | None = None) -> None:
    """Propagate current authenticated tenant identity into PostgreSQL transaction-local settings for RLS."""
    try:
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            return
        db.execute(
            text("SELECT set_config('app.current_user_id', :uid, true), set_config('app.current_user_role', :urole, true)"),
            {"uid": user_id or "", "urole": role or ""},
        )
    except Exception:
        pass


def check_db_health() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
