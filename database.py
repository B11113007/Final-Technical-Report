from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

SQLALCHEMY_DATABASE_URL = "sqlite:///./studioquest.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def _ensure_columns(table_name: str, required_columns: dict[str, str]):
    """Safely add missing columns to an existing SQLite table."""
    with engine.begin() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        existing = {row[1] for row in rows}
        if not existing:
            return
        for col_name, col_def in required_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def ensure_project_columns():
    """Safely add new Step 1/3 columns to existing SQLite projects table if missing."""
    _ensure_columns(
        "projects",
        {
            "country": "TEXT NOT NULL DEFAULT 'TW'",
            "structural_material": "TEXT NOT NULL DEFAULT 'ALL'",
            "start_week": "INTEGER NOT NULL DEFAULT 1",
            "start_date": "TEXT",
        },
    )


def ensure_question_columns():
    """Safely add Step 3 columns to existing SQLite questions table if missing."""
    _ensure_columns(
        "questions",
        {
            "structural_material": "TEXT NOT NULL DEFAULT 'ALL'",
            "tier": "TEXT NOT NULL DEFAULT 'B_一般可用'",
        },
    )


def get_db():
    """Provide a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
