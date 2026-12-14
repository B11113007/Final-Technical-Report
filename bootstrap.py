from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from auth import get_taipei_today_str, hash_password
from database import (
    Base,
    SessionLocal,
    engine,
    ensure_project_columns,
    ensure_question_columns,
)
from models import (
    Classroom,
    ClassroomMember,
    Project,
    Question,
    SavedQuestion,
    User,
    UserQuestionHistory,
)


def _seed_questions_from_bundled_sqlite(db) -> int:
    """Fast-copy the 650 curated MOEX questions from bundled studioquest.db into fresh Postgres/DB."""
    bundled_db = Path(__file__).parent / "studioquest.db"
    if not bundled_db.exists():
        return 0
    src_conn = sqlite3.connect(str(bundled_db))
    src_conn.row_factory = sqlite3.Row
    try:
        rows = src_conn.execute("SELECT * FROM questions").fetchall()
        for r in rows:
            db.add(
                Question(
                    id=r["id"],
                    subject=r["subject"],
                    year=r["year"],
                    question_num=r["question_num"],
                    stem=r["stem"],
                    options=r["options"],
                    answer=r["answer"],
                    typologies=r["typologies"],
                    phases=r["phases"],
                    target_weeks=r["target_weeks"],
                    components=r["components"],
                    slot_role=r["slot_role"],
                    feature_trigger=r["feature_trigger"],
                    task_type=r["task_type"],
                    is_active=r["is_active"],
                    fatality_level=r["fatality_level"],
                    structural_material=r["structural_material"] if "structural_material" in r.keys() else "ALL",
                    tier=r["tier"] if "tier" in r.keys() else "B_一般可用",
                    law_code_ref=r["law_code_ref"],
                    design_tip=r["design_tip"],
                )
            )
        db.commit()
        return len(rows)
    finally:
        src_conn.close()


def _seed_demo_accounts_and_classroom(db) -> None:
    """Seed realistic demo teacher, students, classroom ARCH26, and real mistake analytics."""
    if db.query(User).count() > 0:
        return

    today_str = get_taipei_today_str()
    today_dt = date.fromisoformat(today_str)
    yesterday_str = (today_dt - timedelta(days=1)).isoformat()
    three_days_ago_str = (today_dt - timedelta(days=3)).isoformat()
    demo_pw_hash = hash_password("demo1234")

    # 1. Demo Teacher + Classroom
    teacher = User(
        id="usr_demo_teacher",
        username="teacher@studioquest.edu",
        display_name="Prof. Lin (Studio Critic)",
        role="teacher",
        password_hash=demo_pw_hash,
        xp=0,
        streak_count=0,
        active_project_id="ntust_coliving_01",
    )
    db.add(teacher)

    classroom = Classroom(
        id="cls_arch26",
        name="NTUST Arch Studio IV",
        description="Mid-term Mixed-Use Housing & Seismic Code Cohort",
        join_code="ARCH26",
        teacher_id="usr_demo_teacher",
    )
    db.add(classroom)

    # 2. Demo Students & Their Projects
    demo_students = [
        {
            "id": "usr_demo_student",
            "username": "student@studioquest.edu",
            "display_name": "Alex Chen (Demo)",
            "xp": 240,
            "streak_count": 4,
            "last_completed_date": yesterday_str,
            "project_id": "proj_demo_alex",
            "project_title": "中山青年共享公寓設計",
            "typology_primary": "H2",
            "typology_secondary": "B4",
            "material": "RC",
            "week": 4,
            "joined_at_offset": 4,
        },
        {
            "id": "usr_demo_zheyi",
            "username": "m11513002@studioquest.edu",
            "display_name": "Zhe-Yi Li",
            "xp": 420,
            "streak_count": 7,
            "last_completed_date": today_str,
            "project_id": "proj_demo_zheyi",
            "project_title": "信義跨齡共居宅設計",
            "typology_primary": "H2",
            "typology_secondary": None,
            "material": "RC",
            "week": 4,
            "joined_at_offset": 7,
        },
        {
            "id": "usr_demo_pinyu",
            "username": "b11113014@studioquest.edu",
            "display_name": "Pin-Yu Chen",
            "xp": 180,
            "streak_count": 2,
            "last_completed_date": yesterday_str,
            "project_id": "proj_demo_pinyu",
            "project_title": "松山設計旅店與書店",
            "typology_primary": "B4",
            "typology_secondary": "B3",
            "material": "Steel",
            "week": 4,
            "joined_at_offset": 3,
        },
        {
            "id": "usr_demo_weiting",
            "username": "b11113028@studioquest.edu",
            "display_name": "Wei-Ting Lin",
            "xp": 120,
            "streak_count": 0,
            "last_completed_date": three_days_ago_str,
            "project_id": "proj_demo_weiting",
            "project_title": "淡水木構社區活動中心",
            "typology_primary": "D2",
            "typology_secondary": "A1",
            "material": "Wood",
            "week": 3,
            "joined_at_offset": 5,
        },
    ]

    default_features = json.dumps(
        {
            "has_mezzanine": True,
            "has_basement_parking": True,
            "has_atrium": True,
            "has_mep_plant_rooms": False,
            "requires_barrier_free_units": True,
        }
    )

    now = datetime.now(timezone.utc)
    for idx, st in enumerate(demo_students):
        db.add(
            Project(
                id=st["project_id"],
                owner_id=st["id"],
                title=st["project_title"],
                country="TW",
                typology_primary=st["typology_primary"],
                typology_secondary=st["typology_secondary"],
                structural_material=st["material"],
                current_week=st["week"],
                total_weeks=8,
                start_week=st["week"],
                start_date=today_str,
                features=default_features,
            )
        )
        db.add(
            User(
                id=st["id"],
                username=st["username"],
                display_name=st["display_name"],
                role="student",
                password_hash=demo_pw_hash,
                xp=st["xp"],
                streak_count=st["streak_count"],
                last_completed_date=st["last_completed_date"],
                active_project_id=st["project_id"],
            )
        )
        db.add(
            ClassroomMember(
                classroom_id="cls_arch26",
                user_id=st["id"],
                joined_at=now - timedelta(days=st["joined_at_offset"], hours=idx),
            )
        )

    # 3. Seed realistic UserQuestionHistory & SavedQuestions across actual 650-bank items
    sample_by_subject: dict[str, list[Question]] = {}
    for q in db.query(Question).all():
        bucket = sample_by_subject.setdefault(q.subject, [])
        if len(bucket) < 3:
            bucket.append(q)

    picked_questions: list[Question] = []
    for subj in ("建築結構", "營建法規與實務", "建築構造與施工", "建築環境控制"):
        picked_questions.extend(sample_by_subject.get(subj, [])[:2])

    for q_idx, q in enumerate(picked_questions):
        for st_idx, st in enumerate(demo_students):
            # Make first few questions appear more missed so Instructor Mistake Analytics is expressive
            is_hard = q_idx < 3
            wrong = 2 if (is_hard and st_idx != 1) else (1 if (q_idx + st_idx) % 3 == 0 else 0)
            correct = 0 if (is_hard and wrong > 0) else (2 if st_idx == 1 else 1)
            db.add(
                UserQuestionHistory(
                    user_id=st["id"],
                    project_id=st["project_id"],
                    question_id=q.id,
                    seen_count=correct + wrong,
                    cycle_seen=1,
                    correct_count=correct,
                    wrong_count=wrong,
                    is_relevant=1 if (q_idx + st_idx) % 2 == 0 else 0,
                    last_seen_at=now - timedelta(hours=q_idx + st_idx),
                )
            )
        if q_idx < 2:
            db.add(SavedQuestion(user_id="usr_demo_student", question_id=q.id))
        if q_idx < 3:
            db.add(SavedQuestion(user_id="usr_demo_pinyu", question_id=q.id))

    db.commit()


def bootstrap_database() -> None:
    """Initialize schema, populate 650 MOEX questions if empty, and seed demo classroom."""
    Base.metadata.create_all(bind=engine)
    ensure_project_columns()
    ensure_question_columns()

    db = SessionLocal()
    try:
        q_count = db.query(Question).count()
        if q_count == 0:
            copied = _seed_questions_from_bundled_sqlite(db)
            if copied == 0:
                from import_exam_bank import import_exam_bank
                import_exam_bank()

        if db.get(Project, "ntust_coliving_01") is None:
            demo_features = {
                "has_mezzanine": True,
                "has_basement_parking": True,
                "has_atrium": True,
                "has_mep_plant_rooms": True,
                "requires_barrier_free_units": True,
            }
            db.add(
                Project(
                    id="ntust_coliving_01",
                    title="中山青年共享公寓設計",
                    country="TW",
                    typology_primary="H2",
                    typology_secondary="B4",
                    structural_material="RC",
                    current_week=4,
                    total_weeks=8,
                    start_week=4,
                    start_date=date.today().isoformat(),
                    features=json.dumps(demo_features, ensure_ascii=False),
                )
            )
            db.commit()

        _seed_demo_accounts_and_classroom(db)
    finally:
        db.close()
