from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from auth import get_taipei_today_str, hash_password
from database import (
    Base,
    SessionLocal,
    engine,
    ensure_classroom_columns,
    ensure_classroom_member_columns,
    ensure_project_columns,
    ensure_question_columns,
    ensure_saved_question_columns,
)
from engine import assemble_daily_quest, get_phase_for_week
from models import (
    Classroom,
    ClassroomDailyQuest,
    ClassroomMember,
    ClassroomSubmission,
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
    """Seed realistic demo teacher, students, and classroom ARCH26 if users table is empty."""
    if db.query(User).count() > 0:
        return

    today_str = get_taipei_today_str()
    today_dt = date.fromisoformat(today_str)
    yesterday_str = (today_dt - timedelta(days=1)).isoformat()
    three_days_ago_str = (today_dt - timedelta(days=3)).isoformat()
    demo_pw_hash = hash_password("demo1234")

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

    default_features = json.dumps(
        {
            "has_mezzanine": True,
            "has_basement_parking": True,
            "has_atrium": True,
            "has_mep_plant_rooms": False,
            "requires_barrier_free_units": True,
        }
    )

    cls_proj_id = "proj_cls_arch26"
    db.add(
        Project(
            id=cls_proj_id,
            owner_id="usr_demo_teacher",
            title="NTUST Studio IV · Mixed-Use Co-Living Hub",
            country="TW",
            typology_primary="H2",
            typology_secondary="B4",
            structural_material="RC",
            current_week=4,
            total_weeks=8,
            start_week=4,
            start_date=today_str,
            features=default_features,
        )
    )

    classroom = Classroom(
        id="cls_arch26",
        name="NTUST Arch Studio IV",
        description="Mid-term Mixed-Use Housing & Seismic Code Cohort",
        join_code="ARCH26",
        teacher_id="usr_demo_teacher",
        project_id=cls_proj_id,
    )
    db.add(classroom)

    demo_students = [
        {
            "id": "usr_demo_student",
            "username": "student@studioquest.edu",
            "display_name": "Alex Chen (Demo)",
            "xp": 140,
            "streak_count": 2,
            "last_completed_date": yesterday_str,
            "cls_xp": 220,
            "cls_streak": 4,
            "cls_last_date": yesterday_str,
            "project_id": "proj_demo_alex",
            "project_title": "Personal Practice · Timber Pavilion",
            "typology_primary": "D2",
            "typology_secondary": None,
            "material": "Wood",
            "week": 2,
            "joined_at_offset": 4,
        },
        {
            "id": "usr_demo_zheyi",
            "username": "m11513002@studioquest.edu",
            "display_name": "Zhe-Yi Li",
            "xp": 200,
            "streak_count": 3,
            "last_completed_date": today_str,
            "cls_xp": 340,
            "cls_streak": 6,
            "cls_last_date": today_str,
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
            "xp": 80,
            "streak_count": 1,
            "last_completed_date": yesterday_str,
            "cls_xp": 180,
            "cls_streak": 3,
            "cls_last_date": today_str,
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
            "xp": 60,
            "streak_count": 0,
            "last_completed_date": three_days_ago_str,
            "cls_xp": 100,
            "cls_streak": 0,
            "cls_last_date": three_days_ago_str,
            "project_id": "proj_demo_weiting",
            "project_title": "淡水木構社區活動中心",
            "typology_primary": "D2",
            "typology_secondary": "A1",
            "material": "Wood",
            "week": 3,
            "joined_at_offset": 5,
        },
    ]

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
                project_xp=st["xp"],
                project_streak=st["streak_count"],
                last_completed_date=st["last_completed_date"],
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
                classroom_xp=st["cls_xp"],
                classroom_streak=st["cls_streak"],
                last_completed_date=st["cls_last_date"],
                joined_at=now - timedelta(days=st["joined_at_offset"], hours=idx),
            )
        )

    db.commit()


def _ensure_demo_classroom_daily_state(db) -> None:
    """Idempotently backfill ARCH26 project, daily 5-Q quest, and sample submissions."""
    classroom = db.get(Classroom, "cls_arch26")
    if not classroom:
        return

    today_str = get_taipei_today_str()
    today_dt = date.fromisoformat(today_str)
    yesterday_str = (today_dt - timedelta(days=1)).isoformat()

    if not classroom.project_id or db.get(Project, classroom.project_id) is None:
        cls_proj_id = "proj_cls_arch26"
        if db.get(Project, cls_proj_id) is None:
            demo_features = {
                "has_mezzanine": True,
                "has_basement_parking": True,
                "has_atrium": True,
                "has_mep_plant_rooms": False,
                "requires_barrier_free_units": True,
            }
            db.add(
                Project(
                    id=cls_proj_id,
                    owner_id=classroom.teacher_id,
                    title="NTUST Studio IV · Mixed-Use Co-Living Hub",
                    country="TW",
                    typology_primary="H2",
                    typology_secondary="B4",
                    structural_material="RC",
                    current_week=4,
                    total_weeks=8,
                    start_week=4,
                    start_date=today_str,
                    features=json.dumps(demo_features, ensure_ascii=False),
                )
            )
        classroom.project_id = cls_proj_id
        db.commit()

    # Backfill classroom_xp/streak on existing demo memberships if still at 0/empty
    member_defaults = {
        "usr_demo_student": (220, 4, yesterday_str),
        "usr_demo_zheyi": (340, 6, today_str),
        "usr_demo_pinyu": (180, 3, today_str),
        "usr_demo_weiting": (100, 0, (today_dt - timedelta(days=3)).isoformat()),
    }
    members = db.query(ClassroomMember).filter(ClassroomMember.classroom_id == "cls_arch26").all()
    changed_members = False
    for m in members:
        if m.user_id in member_defaults and m.classroom_xp == 0 and m.last_completed_date is None:
            dxp, dst, ddate = member_defaults[m.user_id]
            m.classroom_xp = dxp
            m.classroom_streak = dst
            m.last_completed_date = ddate
            changed_members = True

    # Backfill independent personal project_xp / project_streak on demo student projects
    demo_proj_defaults = {
        "proj_demo_alex": ("usr_demo_student", 140, 2, yesterday_str),
        "proj_demo_zheyi": ("usr_demo_zheyi", 200, 3, today_str),
        "proj_demo_pinyu": ("usr_demo_pinyu", 80, 1, yesterday_str),
        "proj_demo_weiting": ("usr_demo_weiting", 60, 0, (today_dt - timedelta(days=3)).isoformat()),
    }
    for pid, (_uid, pxp, pst, pdate) in demo_proj_defaults.items():
        pobj = db.get(Project, pid)
        if pobj and int(pobj.project_xp or 0) == 0 and pobj.last_completed_date is None:
            pobj.project_xp = pxp
            pobj.project_streak = pst
            pobj.last_completed_date = pdate
            changed_members = True

    if changed_members:
        db.commit()

    # Ensure today's shared 5-Q quest exists for ARCH26
    cls_project = db.get(Project, classroom.project_id)
    daily_quest = (
        db.query(ClassroomDailyQuest)
        .filter(
            ClassroomDailyQuest.classroom_id == classroom.id,
            ClassroomDailyQuest.quest_date == today_str,
        )
        .order_by(ClassroomDailyQuest.set_number.desc())
        .first()
    )
    if daily_quest is None and cls_project is not None:
        week = cls_project.current_week or 4
        phase = get_phase_for_week(week, cls_project.total_weeks or 8)
        assembled = assemble_daily_quest(db=db, project=cls_project, week=week, user_id=None)
        q_ids = [q["id"] for q in assembled["questions"]]
        daily_quest = ClassroomDailyQuest(
            id=f"cdq_{classroom.id}_{today_str}_1",
            classroom_id=classroom.id,
            quest_date=today_str,
            set_number=1,
            week=week,
            phase=phase,
            question_ids=json.dumps(q_ids),
        )
        db.add(daily_quest)
        db.commit()

    # Seed realistic classroom submissions for 3 classmates (leaving usr_demo_student free to play today!)
    if daily_quest and db.query(ClassroomSubmission).filter(ClassroomSubmission.classroom_id == "cls_arch26").count() == 0:
        q_ids = json.loads(daily_quest.question_ids)
        q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()}
        option_keys = ["A", "B", "C", "D"]
        now = datetime.now(timezone.utc)

        # Pattern: which slots each classmate gets right vs wrong (gives realistic partial misses on Slot 2 & Slot 3)
        demo_submitters = [
            ("usr_demo_zheyi", [True, False, True, True, True], 20),
            ("usr_demo_pinyu", [True, False, False, True, True], 45),
            ("usr_demo_weiting", [False, False, False, True, False], 90),
        ]
        for uid, pattern, mins_ago in demo_submitters:
            details = []
            score = 0
            for idx, qid in enumerate(q_ids):
                q = q_map.get(qid)
                if not q:
                    continue
                corr_idx = option_keys.index(q.answer) if q.answer in option_keys else 0
                is_ok = pattern[idx] if idx < len(pattern) else True
                sel_idx = corr_idx if is_ok else (corr_idx + 1 + (idx % 2)) % 4
                if is_ok:
                    score += 1
                details.append(
                    {
                        "question_id": qid,
                        "selected_index": sel_idx,
                        "selected_letter": option_keys[sel_idx],
                        "correct_index": corr_idx,
                        "correct_letter": option_keys[corr_idx],
                        "is_correct": is_ok,
                    }
                )
            db.add(
                ClassroomSubmission(
                    id=f"csub_{uid}_{today_str}_1",
                    classroom_id="cls_arch26",
                    daily_quest_id=daily_quest.id,
                    user_id=uid,
                    quest_date=today_str,
                    set_number=daily_quest.set_number,
                    week=daily_quest.week,
                    phase=daily_quest.phase,
                    score=score,
                    total_questions=len(details),
                    xp_earned=score * 20,
                    details_json=json.dumps(details, ensure_ascii=False),
                    submitted_at=now - timedelta(minutes=mins_ago),
                )
            )

        # Classroom-scoped bookmarks so Top Bookmarked KPI starts populated
        if len(q_ids) >= 2:
            existing_cls_saved = (
                db.query(SavedQuestion)
                .filter(SavedQuestion.classroom_id == "cls_arch26")
                .count()
            )
            if existing_cls_saved == 0:
                db.add(SavedQuestion(user_id="usr_demo_zheyi", question_id=q_ids[1], classroom_id="cls_arch26"))
                db.add(SavedQuestion(user_id="usr_demo_pinyu", question_id=q_ids[1], classroom_id="cls_arch26"))
                db.add(SavedQuestion(user_id="usr_demo_weiting", question_id=q_ids[2], classroom_id="cls_arch26"))
        db.commit()


def bootstrap_database() -> None:
    """Initialize schema, populate 650 MOEX questions if empty, and seed demo classroom."""
    Base.metadata.create_all(bind=engine)
    ensure_project_columns()
    ensure_question_columns()
    ensure_classroom_columns()
    ensure_classroom_member_columns()
    ensure_saved_question_columns()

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
        _ensure_demo_classroom_daily_state(db)
    finally:
        db.close()
