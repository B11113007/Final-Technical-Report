from datetime import date, datetime, timezone
from sqlalchemy import Column, DateTime, Integer, Text
from database import Base


class Project(Base):
    """Architecture studio project with jurisdiction, typology, dynamic week progress, and feature flags."""

    __tablename__ = "projects"

    id = Column(Text, primary_key=True, index=True)
    title = Column(Text, nullable=False)
    country = Column(Text, nullable=False, default="TW")
    typology_primary = Column(Text, nullable=False)
    typology_secondary = Column(Text, nullable=True)
    structural_material = Column(Text, nullable=False, default="ALL")
    current_week = Column(Integer, default=1, nullable=False)
    total_weeks = Column(Integer, default=8, nullable=False)
    start_week = Column(Integer, default=1, nullable=False)
    start_date = Column(Text, default=lambda: date.today().isoformat(), nullable=True)
    features = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Question(Base):
    """Licensing exam question indexed with StudioQuest multi-dimensional taxonomy."""

    __tablename__ = "questions"

    id = Column(Text, primary_key=True, index=True)
    subject = Column(Text, nullable=False)
    year = Column(Integer, nullable=True)
    question_num = Column(Integer, nullable=True)
    stem = Column(Text, nullable=False)
    options = Column(Text, nullable=False, default="{}")
    answer = Column(Text, nullable=False)
    typologies = Column(Text, nullable=False, default="[]")
    phases = Column(Text, nullable=False, default="[]")
    target_weeks = Column(Text, nullable=False, default="[]")
    components = Column(Text, nullable=False, default="[]")
    slot_role = Column(Text, nullable=False)
    feature_trigger = Column(Text, nullable=True)
    task_type = Column(Text, nullable=False)
    is_active = Column(Integer, nullable=False, default=1)
    fatality_level = Column(Text, nullable=False)
    structural_material = Column(Text, nullable=False, default="ALL")
    tier = Column(Text, nullable=False, default="B_一般可用")
    law_code_ref = Column(Text, nullable=True)
    design_tip = Column(Text, nullable=True)


class UserQuestionHistory(Base):
    """Per-user per-project answer and exposure history for soft anti-repetition decay."""

    __tablename__ = "user_question_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Text, nullable=False, index=True)
    project_id = Column(Text, nullable=False, index=True)
    question_id = Column(Text, nullable=False, index=True)
    seen_count = Column(Integer, nullable=False, default=0)
    cycle_seen = Column(Integer, nullable=False, default=0)
    correct_count = Column(Integer, nullable=False, default=0)
    wrong_count = Column(Integer, nullable=False, default=0)
    is_relevant = Column(Integer, nullable=False, default=0)
    last_seen_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
