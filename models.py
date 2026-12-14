from datetime import date, datetime, timezone
from sqlalchemy import Column, DateTime, Integer, Text
from database import Base


class User(Base):
    """Authenticated user account (student or teacher) with server-managed XP & streak."""

    __tablename__ = "users"

    id = Column(Text, primary_key=True, index=True)
    username = Column(Text, nullable=False, unique=True, index=True)
    display_name = Column(Text, nullable=False)
    role = Column(Text, nullable=False, default="student")  # 'student' | 'teacher'
    password_hash = Column(Text, nullable=False)
    xp = Column(Integer, nullable=False, default=0)
    streak_count = Column(Integer, nullable=False, default=0)
    last_completed_date = Column(Text, nullable=True)  # YYYY-MM-DD (Taipei/server date)
    active_project_id = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class UserSession(Base):
    """Server-side opaque session tokens hashed with SHA-256 (HttpOnly cookie)."""

    __tablename__ = "user_sessions"

    token_hash = Column(Text, primary_key=True)
    user_id = Column(Text, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class SavedQuestion(Base):
    """Per-user bookmarked questions strictly isolated between Personal Projects & Classrooms."""

    __tablename__ = "saved_questions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Text, nullable=False, index=True)
    question_id = Column(Text, nullable=False, index=True)
    classroom_id = Column(Text, nullable=True, index=True)
    project_id = Column(Text, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Classroom(Base):
    """Studio classroom managed by a teacher with a unique 6-character invite code & design project."""

    __tablename__ = "classrooms"

    id = Column(Text, primary_key=True, index=True)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    join_code = Column(Text, nullable=False, unique=True, index=True)
    teacher_id = Column(Text, nullable=False, index=True)
    project_id = Column(Text, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ClassroomMember(Base):
    """Student membership mapping with isolated classroom XP and daily streak."""

    __tablename__ = "classroom_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    classroom_id = Column(Text, nullable=False, index=True)
    user_id = Column(Text, nullable=False, index=True)
    classroom_xp = Column(Integer, nullable=False, default=0)
    classroom_streak = Column(Integer, nullable=False, default=0)
    last_completed_date = Column(Text, nullable=True)
    joined_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ClassroomDailyQuest(Base):
    """Shared daily 5-question set for an entire classroom (same 5 questions for all students)."""

    __tablename__ = "classroom_daily_quests"

    id = Column(Text, primary_key=True, index=True)
    classroom_id = Column(Text, nullable=False, index=True)
    quest_date = Column(Text, nullable=False, index=True)
    set_number = Column(Integer, nullable=False, default=1)
    week = Column(Integer, nullable=False, default=1)
    phase = Column(Text, nullable=False, default="S1_Site")
    question_ids = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ClassroomSubmission(Base):
    """Individual student's full 5-question answer record inside a classroom."""

    __tablename__ = "classroom_submissions"

    id = Column(Text, primary_key=True, index=True)
    classroom_id = Column(Text, nullable=False, index=True)
    daily_quest_id = Column(Text, nullable=False, index=True)
    user_id = Column(Text, nullable=False, index=True)
    quest_date = Column(Text, nullable=False, index=True)
    set_number = Column(Integer, nullable=False, default=1)
    week = Column(Integer, nullable=False, default=1)
    phase = Column(Text, nullable=False, default="S1_Site")
    score = Column(Integer, nullable=False, default=0)
    total_questions = Column(Integer, nullable=False, default=5)
    xp_earned = Column(Integer, nullable=False, default=0)
    details_json = Column(Text, nullable=False, default="[]")
    submitted_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Project(Base):
    """Architecture studio project with owner, jurisdiction, typology, dynamic week progress, and flags."""

    __tablename__ = "projects"

    id = Column(Text, primary_key=True, index=True)
    owner_id = Column(Text, nullable=True, index=True)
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
    project_xp = Column(Integer, nullable=False, default=0)
    project_streak = Column(Integer, nullable=False, default=0)
    last_completed_date = Column(Text, nullable=True)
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
