import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker


def _build_database_url() -> str:
    raw_url = (os.getenv("DATABASE_URL") or "").strip()
    if not raw_url:
        return "sqlite:///./studioquest.db"
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://") and "+psycopg" not in raw_url:
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


SQLALCHEMY_DATABASE_URL = _build_database_url()
IS_SQLITE = SQLALCHEMY_DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_pre_ping=True,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def _ensure_columns(table_name: str, required_columns: dict[str, str]):
    """Safely add missing columns to an existing SQLite or PostgreSQL table."""
    inspector = inspect(engine)
    if not inspector.has_table(table_name):
        return
    existing = {col["name"] for col in inspector.get_columns(table_name)}
    with engine.begin() as conn:
        for col_name, col_def in required_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def ensure_project_columns():
    """Safely add Step 1/3/Cloud Auth and per-project progress columns to projects."""
    _ensure_columns(
        "projects",
        {
            "owner_id": "TEXT",
            "country": "TEXT NOT NULL DEFAULT 'TW'",
            "structural_material": "TEXT NOT NULL DEFAULT 'ALL'",
            "start_week": "INTEGER NOT NULL DEFAULT 1",
            "start_date": "TEXT",
            "project_xp": "INTEGER NOT NULL DEFAULT 0",
            "project_streak": "INTEGER NOT NULL DEFAULT 0",
            "last_completed_date": "TEXT",
        },
    )


def ensure_question_columns():
    """Safely add Step 3 columns to existing questions table if missing."""
    _ensure_columns(
        "questions",
        {
            "structural_material": "TEXT NOT NULL DEFAULT 'ALL'",
            "tier": "TEXT NOT NULL DEFAULT 'B_一般可用'",
        },
    )


def ensure_classroom_columns():
    """Safely add teacher-assigned project link to classrooms table if missing."""
    _ensure_columns(
        "classrooms",
        {
            "project_id": "TEXT",
        },
    )


def ensure_classroom_member_columns():
    """Safely add isolated classroom XP & streak columns to classroom_members."""
    _ensure_columns(
        "classroom_members",
        {
            "classroom_xp": "INTEGER NOT NULL DEFAULT 0",
            "classroom_streak": "INTEGER NOT NULL DEFAULT 0",
            "last_completed_date": "TEXT",
        },
    )


def ensure_saved_question_columns():
    """Safely add classroom_id and project_id isolation columns to saved_questions."""
    _ensure_columns(
        "saved_questions",
        {
            "classroom_id": "TEXT",
            "project_id": "TEXT",
        },
    )


def get_db():
    """Provide a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
