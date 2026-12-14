from datetime import date, datetime, timezone
import json
from pathlib import Path
import secrets
from typing import Dict, List, Optional
import uuid
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth import (
    COOKIE_NAME,
    clear_session_cookie,
    create_session,
    delete_session,
    extract_request_token,
    get_effective_streak,
    get_optional_user,
    get_taipei_today_str,
    hash_password,
    require_teacher,
    require_user,
    set_session_cookie,
    update_user_streak,
    verify_password,
)
from bootstrap import bootstrap_database
from database import get_db
from engine import _serialize_question, assemble_daily_quest, get_phase_for_week
from models import (
    Classroom,
    ClassroomMember,
    Project,
    Question,
    SavedQuestion,
    User,
    UserQuestionHistory,
)
from schemas import (
    ClassroomCreateRequest,
    ClassroomJoinRequest,
    LoginRequest,
    ProjectCreateRequest,
    ProjectFeatures,
    ProjectOut,
    ProjectUpdateRequest,
    RegisterRequest,
    SyllabusParseResponse,
)
from syllabus_parser import TYPOLOGY_DISPLAY_NAMES, TYPOLOGY_ENGLISH_LABELS, parse_syllabus_pdf

bootstrap_database()

app = FastAPI(
    title="StudioQuest Backend API",
    description="Authenticated 5-Slot Recommendation Engine, Cloud Storage & Classroom Analytics API",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def compute_effective_week(project: Project, today: Optional[date] = None) -> int:
    """Compute Duolingo-style automatic week progression clamped to [1, total_weeks]."""
    ref_today = today or date.today()
    start_week = project.start_week or project.current_week or 1
    total_weeks = max(1, min(project.total_weeks or 8, 16))
    if project.start_date:
        try:
            start_dt = date.fromisoformat(project.start_date)
            elapsed_weeks = max(0, (ref_today - start_dt).days // 7)
            return min(total_weeks, start_week + elapsed_weeks)
        except ValueError:
            pass
    return min(total_weeks, max(1, project.current_week or 1))


def _serialize_project(project: Project) -> ProjectOut:
    raw_features = json.loads(project.features) if project.features else {}
    features = ProjectFeatures(**raw_features)
    effective_week = compute_effective_week(project)
    total_weeks = project.total_weeks or 8
    feature_flags = [k for k, v in features.model_dump().items() if v]
    return ProjectOut(
        id=project.id,
        title=project.title,
        country=project.country or "TW",
        typology_primary=project.typology_primary,
        typology_secondary=project.typology_secondary,
        structural_material=project.structural_material or "ALL",
        total_weeks=total_weeks,
        current_week=project.current_week,
        start_week=project.start_week or 1,
        start_date=project.start_date or date.today().isoformat(),
        effective_week=effective_week,
        phase=get_phase_for_week(effective_week, total_weeks),
        features=features,
        feature_flags=feature_flags,
    )


def _serialize_user_me(db: Session, user: User) -> dict:
    """Build authenticated user profile payload from cloud database state."""
    today_str = get_taipei_today_str()
    project = db.get(Project, user.active_project_id) if user.active_project_id else None
    if project is None:
        project = db.query(Project).filter(Project.owner_id == user.id).first()
    saved_ids = [
        r.question_id
        for r in db.query(SavedQuestion)
        .filter(SavedQuestion.user_id == user.id)
        .order_by(SavedQuestion.created_at.desc())
        .all()
    ]
    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "xp": int(user.xp or 0),
            "streak_count": get_effective_streak(user, today_str),
            "last_completed_date": user.last_completed_date,
            "completed_today": user.last_completed_date == today_str,
            "active_project_id": project.id if project else user.active_project_id,
        },
        "active_project": _serialize_project(project).model_dump() if project else None,
        "saved_question_ids": saved_ids,
    }


def _generate_join_code(db: Session) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if not db.query(Classroom).filter(Classroom.join_code == code).first():
            return code
    return uuid.uuid4().hex[:6].upper()


class QuestAssembleRequest(BaseModel):
    project_id: Optional[str] = Field("ntust_coliving_01", examples=["ntust_coliving_01"])
    week: Optional[int] = Field(None, ge=1, le=16, examples=[4])
    user_id: Optional[str] = None
    typology: Optional[str] = None
    structural_material: Optional[str] = None
    phase: Optional[str] = None
    current_week: Optional[int] = Field(None, ge=1, le=16)
    feature_flags: Optional[List[str]] = None


class QuestionOut(BaseModel):
    id: str
    quest_role: str
    slot_role: str
    slot_type: str
    slot_label: str
    subject: str
    phase: Optional[str] = None
    typologies: List[str] = Field(default_factory=list)
    structural_material: Optional[str] = "ALL"
    component: str
    stem: str
    options: Dict[str, str]
    options_list: List[str]
    answer: str
    correct_index: int
    fatality_level: str
    law_code_ref: Optional[str] = None
    law_reference: Optional[str] = None
    design_tip: Optional[str] = None
    design_tip_error: Optional[str] = None
    design_tip_correct: Optional[str] = None


class QuestAssembleResponse(BaseModel):
    status: str
    quest_id: str
    project_id: str
    title: str
    week: int
    phase: str
    total_questions: int
    questions: List[QuestionOut]
    bonus_question: Optional[QuestionOut] = None


class QuestResultItem(BaseModel):
    question_id: str
    selected_index: Optional[int] = Field(None, ge=0, le=3)
    is_correct: Optional[bool] = None
    is_relevant: Optional[bool] = False


class QuestSubmitRequest(BaseModel):
    quest_id: str
    user_id: Optional[str] = None
    project_id: Optional[str] = None
    results: List[QuestResultItem]


class ResetHistoryRequest(BaseModel):
    user_id: Optional[str] = None


@app.get("/")
def root():
    """Serve the aligned frontend HTML at the root URL for seamless deployment."""
    return FileResponse(Path(__file__).parent / "frontend" / "index.html")


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/app")
def serve_frontend():
    """Serve the aligned frontend HTML directly over HTTP."""
    return FileResponse(Path(__file__).parent / "frontend" / "index.html")


# =============================================================================
# AUTHENTICATION & CLOUD PROFILE ENDPOINTS (Zero localStorage / HttpOnly Cookie)
# =============================================================================


@app.post("/api/auth/register")
def register_account(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Create a Student or Teacher account and issue an HttpOnly session cookie."""
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=409, detail="Username or email is already registered.")

    user_id = f"usr_{uuid.uuid4().hex[:10]}"
    proj_id: Optional[str] = None

    if payload.role == "student":
        proj_id = f"proj_{uuid.uuid4().hex[:8]}"
        default_features = {
            "has_mezzanine": False,
            "has_basement_parking": True,
            "has_atrium": False,
            "has_mep_plant_rooms": False,
            "requires_barrier_free_units": True,
        }
        db.add(
            Project(
                id=proj_id,
                owner_id=user_id,
                title=f"{payload.display_name.strip()}'s Studio Project",
                country="TW",
                typology_primary="H2",
                typology_secondary=None,
                structural_material="RC",
                current_week=1,
                total_weeks=8,
                start_week=1,
                start_date=get_taipei_today_str(),
                features=json.dumps(default_features, ensure_ascii=False),
            )
        )

    user = User(
        id=user_id,
        username=payload.username,
        display_name=payload.display_name.strip(),
        role=payload.role,
        password_hash=hash_password(payload.password),
        xp=0,
        streak_count=0,
        active_project_id=proj_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_session(db, user.id)
    if request.headers.get("x-auth-mode", "").lower() != "bearer":
        set_session_cookie(response, request, token)
    payload_out = _serialize_user_me(db, user)
    payload_out["session_token"] = token
    return payload_out


@app.post("/api/auth/login")
def login_account(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Authenticate an existing account and issue a server session token."""
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    token = create_session(db, user.id)
    if request.headers.get("x-auth-mode", "").lower() != "bearer":
        set_session_cookie(response, request, token)
    payload_out = _serialize_user_me(db, user)
    payload_out["session_token"] = token
    return payload_out


@app.post("/api/auth/logout")
def logout_account(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Destroy the active server-side session for this tab/cookie."""
    delete_session(db, extract_request_token(request))
    if request.cookies.get(COOKIE_NAME):
        clear_session_cookie(response)
    return {"status": "logged_out"}


@app.get("/api/auth/me")
def get_current_user_profile(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return authenticated user identity, server XP/streak, project, and saved IDs."""
    return _serialize_user_me(db, user)


# =============================================================================
# CLOUD SAVED QUESTIONS ENDPOINTS
# =============================================================================


@app.get("/api/saved-questions")
def list_saved_questions(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return full serialized details of questions bookmarked by the logged-in user."""
    saved_rows = (
        db.query(SavedQuestion)
        .filter(SavedQuestion.user_id == user.id)
        .order_by(SavedQuestion.created_at.desc())
        .all()
    )
    if not saved_rows:
        return {"items": []}
    q_ids = [row.question_id for row in saved_rows]
    q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()}
    items = []
    for row in saved_rows:
        q = q_map.get(row.question_id)
        if q:
            serialized = _serialize_question(q, q.slot_role or "Saved_Review")
            serialized["saved_at"] = row.created_at.isoformat() if row.created_at else None
            items.append(serialized)
    return {"items": items}


@app.post("/api/saved-questions/{question_id}")
def save_question_bookmark(
    question_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Bookmark an exam question into the cloud database."""
    q = db.get(Question, question_id)
    if not q:
        raise HTTPException(status_code=404, detail=f"Question '{question_id}' not found.")
    existing = (
        db.query(SavedQuestion)
        .filter(SavedQuestion.user_id == user.id, SavedQuestion.question_id == question_id)
        .first()
    )
    if not existing:
        db.add(SavedQuestion(user_id=user.id, question_id=question_id))
        db.commit()
    return {"status": "saved", "question_id": question_id}


@app.delete("/api/saved-questions/{question_id}")
def delete_question_bookmark(
    question_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Remove a bookmarked exam question from the cloud database."""
    db.query(SavedQuestion).filter(
        SavedQuestion.user_id == user.id,
        SavedQuestion.question_id == question_id,
    ).delete()
    db.commit()
    return {"status": "removed", "question_id": question_id}


# =============================================================================
# TYPOLOGIES, SYLLABUS PARSER & PROJECT PROFILE ENDPOINTS
# =============================================================================


@app.get("/api/typologies")
def list_typologies():
    """Return all 24 official Taiwan building use groups for manual selection/override."""
    return {
        "country": "TW",
        "typologies": [
            {"code": code, "label": label}
            for code, label in TYPOLOGY_ENGLISH_LABELS.items()
        ],
    }


@app.post("/api/syllabus/parse", response_model=SyllabusParseResponse)
async def parse_syllabus(
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """Parse uploaded studio syllabus PDF into the unified ProjectProfile draft."""
    if file is not None:
        pdf_bytes = await file.read()
        if pdf_bytes:
            return parse_syllabus_pdf(
                pdf_bytes=pdf_bytes,
                file_name=file.filename or "uploaded_syllabus.pdf",
            )

    project = db.get(Project, "ntust_coliving_01")
    raw_features = json.loads(project.features) if project and project.features else {}
    features = ProjectFeatures(**raw_features)
    feature_flags = [k for k, v in features.model_dump().items() if v]
    current_week = project.current_week if project else 4
    total_weeks = project.total_weeks if project else 8
    primary = project.typology_primary if project else "H2"

    return SyllabusParseResponse(
        project_id=project.id if project else "ntust_coliving_01",
        file_name="112-2 中山青年共享公寓設計.pdf",
        title=project.title if project else "中山青年共享公寓設計",
        country=project.country if project else "TW",
        typology=primary,
        typology_primary=primary,
        typology_secondary=project.typology_secondary if project else "B4",
        total_weeks=total_weeks,
        current_week=current_week,
        phase=get_phase_for_week(current_week),
        has_explicit_schedule=True,
        features=features,
        feature_flags=feature_flags,
        warnings=[],
    )


@app.post("/api/projects", response_model=ProjectOut)
def create_or_confirm_project(
    payload: ProjectCreateRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Create or update a project manually or from a confirmed PDF draft."""
    project_id = payload.id or (user.active_project_id if user and user.active_project_id else f"proj_{uuid.uuid4().hex[:8]}")
    effective_current = min(payload.current_week, payload.total_weeks)
    today_str = get_taipei_today_str()
    features_json = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    existing = db.get(Project, project_id)
    if existing:
        if user and existing.owner_id and existing.owner_id != user.id:
            # Avoid modifying another user's project; allocate a personal project for this user
            project_id = f"proj_{uuid.uuid4().hex[:8]}"
            existing = None

    if existing:
        if user and not existing.owner_id:
            existing.owner_id = user.id
        existing.title = payload.title
        existing.country = payload.country
        existing.typology_primary = payload.typology_primary
        existing.typology_secondary = payload.typology_secondary
        existing.structural_material = payload.structural_material
        existing.total_weeks = payload.total_weeks
        existing.current_week = effective_current
        existing.start_week = effective_current
        existing.start_date = today_str
        existing.features = features_json
        if user:
            user.active_project_id = existing.id
        db.commit()
        db.refresh(existing)
        return _serialize_project(existing)

    new_project = Project(
        id=project_id,
        owner_id=user.id if user else None,
        title=payload.title,
        country=payload.country,
        typology_primary=payload.typology_primary,
        typology_secondary=payload.typology_secondary,
        structural_material=payload.structural_material,
        total_weeks=payload.total_weeks,
        current_week=effective_current,
        start_week=effective_current,
        start_date=today_str,
        features=features_json,
    )
    db.add(new_project)
    if user:
        user.active_project_id = new_project.id
    db.commit()
    db.refresh(new_project)
    return _serialize_project(new_project)


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: Session = Depends(get_db)):
    """Fetch a project with dynamically computed effective_week."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return _serialize_project(project)


@app.patch("/api/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Adjust week (1-16), total_weeks, typology, material, country, or feature flags."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if user and project.owner_id and project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this project.")

    if payload.title is not None:
        project.title = payload.title
    if payload.country is not None:
        project.country = payload.country
    if payload.typology_primary is not None:
        project.typology_primary = payload.typology_primary
    if payload.typology_secondary is not None:
        project.typology_secondary = payload.typology_secondary
    if payload.structural_material is not None:
        project.structural_material = payload.structural_material
    if payload.total_weeks is not None:
        project.total_weeks = payload.total_weeks
    if payload.current_week is not None:
        clamped = min(payload.current_week, project.total_weeks)
        project.current_week = clamped
        project.start_week = clamped
        project.start_date = get_taipei_today_str()
    if payload.features is not None:
        project.features = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


# =============================================================================
# 5-SLOT DAILY QUEST ASSEMBLY & SERVER-GRADED SUBMISSION
# =============================================================================


@app.post("/api/quest/assemble", response_model=QuestAssembleResponse)
def assemble_quest(
    payload: QuestAssembleRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    project_id = payload.project_id or (user.active_project_id if user and user.active_project_id else "ntust_coliving_01")
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_id}' not found.",
        )

    raw_week = payload.week if payload.week is not None else payload.current_week
    max_weeks = max(1, min(project.total_weeks or 8, 16))
    if raw_week is not None:
        target_week = min(max(raw_week, 1), max_weeks)
    else:
        target_week = compute_effective_week(project)

    override_features = None
    if payload.feature_flags is not None:
        flag_set = set(payload.feature_flags)
        override_features = ProjectFeatures(
            has_mezzanine="has_mezzanine" in flag_set,
            has_basement_parking="has_basement_parking" in flag_set,
            has_atrium="has_atrium" in flag_set,
            has_mep_plant_rooms="has_mep_plant_rooms" in flag_set,
            requires_barrier_free_units="requires_barrier_free_units" in flag_set,
        ).model_dump()

    effective_user_id = user.id if user else payload.user_id

    result = assemble_daily_quest(
        db=db,
        project=project,
        week=target_week,
        override_features=override_features,
        override_typology=payload.typology,
        user_id=effective_user_id,
        override_material=payload.structural_material,
    )
    result["quest_id"] = f"quest_{project.id}_w{target_week}"
    return result


@app.post("/api/quest/submit")
def submit_quest(
    payload: QuestSubmitRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Grade quest answers server-side, update history, XP, and server-enforced 1/day streak."""
    now = datetime.now(timezone.utc)
    effective_user_id = user.id if user else payload.user_id
    proj_id = payload.project_id or (user.active_project_id if user and user.active_project_id else "ntust_coliving_01")

    q_ids = [item.question_id for item in payload.results]
    q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()} if q_ids else {}
    option_keys = ["A", "B", "C", "D"]

    graded_results: list[tuple[QuestResultItem, bool]] = []
    for item in payload.results:
        q = q_map.get(item.question_id)
        if q is not None and item.selected_index is not None and q.answer in option_keys:
            server_correct = item.selected_index == option_keys.index(q.answer)
        else:
            server_correct = bool(item.is_correct)
        graded_results.append((item, server_correct))

    if effective_user_id:
        existing_rows = {
            h.question_id: h
            for h in db.query(UserQuestionHistory)
            .filter(
                UserQuestionHistory.user_id == effective_user_id,
                UserQuestionHistory.project_id == proj_id,
            )
            .all()
        }
        for item, is_correct in graded_results:
            hist = existing_rows.get(item.question_id)
            if hist is None:
                hist = UserQuestionHistory(
                    user_id=effective_user_id,
                    project_id=proj_id,
                    question_id=item.question_id,
                    seen_count=1,
                    cycle_seen=1,
                    correct_count=1 if is_correct else 0,
                    wrong_count=0 if is_correct else 1,
                    is_relevant=1 if item.is_relevant else 0,
                    last_seen_at=now,
                )
                db.add(hist)
                existing_rows[item.question_id] = hist
            else:
                hist.seen_count += 1
                hist.cycle_seen += 1
                if is_correct:
                    hist.correct_count += 1
                else:
                    hist.wrong_count += 1
                if item.is_relevant is not None:
                    hist.is_relevant = 1 if item.is_relevant else 0
                hist.last_seen_at = now

    correct_count = sum(1 for _, ok in graded_results if ok)
    xp_earned = correct_count * 20
    total_xp = xp_earned
    streak_count = 0
    streak_incremented = False

    if user is not None:
        user.xp = int(user.xp or 0) + xp_earned
        total_xp = user.xp
        streak_count, streak_incremented = update_user_streak(user, get_taipei_today_str())

    if effective_user_id or user is not None:
        db.commit()

    return {
        "status": "success",
        "quest_id": payload.quest_id,
        "saved_count": len(graded_results),
        "correct_count": correct_count,
        "xp_earned": xp_earned,
        "total_xp": total_xp,
        "streak_count": streak_count,
        "streak_incremented": streak_incremented,
    }


@app.post("/api/projects/{project_id}/reset-history")
def reset_project_history(
    project_id: str,
    payload: Optional[ResetHistoryRequest] = None,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Reset per-pool cycle_seen counters after completing a design cycle."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    query = db.query(UserQuestionHistory).filter(UserQuestionHistory.project_id == project_id)
    target_uid = user.id if user else (payload.user_id if payload else None)
    if target_uid:
        query = query.filter(UserQuestionHistory.user_id == target_uid)
    updated = query.update({"cycle_seen": 0}, synchronize_session=False)
    db.commit()
    return {"status": "success", "project_id": project_id, "reset_rows": updated}


# =============================================================================
# CLASSROOM COMMUNITY, LEADERBOARD & TEACHER MISTAKE ANALYTICS
# =============================================================================


def _serialize_classroom_summary(db: Session, classroom: Classroom) -> dict:
    teacher = db.get(User, classroom.teacher_id)
    member_count = (
        db.query(ClassroomMember)
        .filter(ClassroomMember.classroom_id == classroom.id)
        .count()
    )
    return {
        "id": classroom.id,
        "name": classroom.name,
        "description": classroom.description or "",
        "join_code": classroom.join_code,
        "teacher_id": classroom.teacher_id,
        "teacher_name": teacher.display_name if teacher else "Instructor",
        "member_count": member_count,
        "created_at": classroom.created_at.isoformat() if classroom.created_at else None,
    }


@app.post("/api/classrooms")
def create_classroom(
    payload: ClassroomCreateRequest,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only endpoint to create a classroom with a 6-char invite code."""
    classroom = Classroom(
        id=f"cls_{uuid.uuid4().hex[:8]}",
        name=payload.name.strip(),
        description=(payload.description or "").strip(),
        join_code=_generate_join_code(db),
        teacher_id=teacher.id,
    )
    db.add(classroom)
    db.commit()
    db.refresh(classroom)
    return _serialize_classroom_summary(db, classroom)


@app.get("/api/classrooms")
def list_my_classrooms(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """List classrooms owned by this teacher or joined by this student."""
    if user.role == "teacher":
        rows = (
            db.query(Classroom)
            .filter(Classroom.teacher_id == user.id)
            .order_by(Classroom.created_at.desc())
            .all()
        )
    else:
        member_cls_ids = [
            m.classroom_id
            for m in db.query(ClassroomMember).filter(ClassroomMember.user_id == user.id).all()
        ]
        rows = (
            db.query(Classroom)
            .filter(Classroom.id.in_(member_cls_ids))
            .order_by(Classroom.created_at.desc())
            .all()
            if member_cls_ids
            else []
        )
    return {"classrooms": [_serialize_classroom_summary(db, c) for c in rows]}


@app.post("/api/classrooms/join")
def join_classroom(
    payload: ClassroomJoinRequest,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Join a classroom using its 6-character invite code."""
    classroom = db.query(Classroom).filter(Classroom.join_code == payload.join_code).first()
    if not classroom:
        raise HTTPException(status_code=404, detail=f"Classroom code '{payload.join_code}' not found.")

    if classroom.teacher_id == user.id:
        return {"status": "owner", "classroom": _serialize_classroom_summary(db, classroom)}

    existing = (
        db.query(ClassroomMember)
        .filter(
            ClassroomMember.classroom_id == classroom.id,
            ClassroomMember.user_id == user.id,
        )
        .first()
    )
    if not existing:
        db.add(ClassroomMember(classroom_id=classroom.id, user_id=user.id))
        db.commit()

    return {"status": "joined", "classroom": _serialize_classroom_summary(db, classroom)}


@app.delete("/api/classrooms/{classroom_id}/leave")
def leave_classroom(
    classroom_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Leave a previously joined classroom."""
    db.query(ClassroomMember).filter(
        ClassroomMember.classroom_id == classroom_id,
        ClassroomMember.user_id == user.id,
    ).delete()
    db.commit()
    return {"status": "left", "classroom_id": classroom_id}


def _assert_classroom_access(db: Session, classroom_id: str, user: User) -> Classroom:
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id == user.id:
        return classroom
    member = (
        db.query(ClassroomMember)
        .filter(
            ClassroomMember.classroom_id == classroom_id,
            ClassroomMember.user_id == user.id,
        )
        .first()
    )
    if not member:
        raise HTTPException(status_code=403, detail="Join this classroom to view its leaderboard.")
    return classroom


@app.get("/api/classrooms/{classroom_id}/leaderboard")
def get_classroom_leaderboard(
    classroom_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return live Streak & XP rankings for all members in a classroom."""
    classroom = _assert_classroom_access(db, classroom_id, user)
    today_str = get_taipei_today_str()

    memberships = (
        db.query(ClassroomMember)
        .filter(ClassroomMember.classroom_id == classroom_id)
        .all()
    )
    member_ids = [m.user_id for m in memberships]
    if not member_ids:
        return {
            "classroom": _serialize_classroom_summary(db, classroom),
            "leaderboard": [],
        }

    users = db.query(User).filter(User.id.in_(member_ids)).all()
    histories = (
        db.query(UserQuestionHistory)
        .filter(UserQuestionHistory.user_id.in_(member_ids))
        .all()
    )
    proj_ids = [u.active_project_id for u in users if u.active_project_id]
    projects = (
        {p.id: p for p in db.query(Project).filter(Project.id.in_(proj_ids)).all()}
        if proj_ids
        else {}
    )

    stats_by_user: dict[str, dict[str, int]] = {}
    for h in histories:
        st = stats_by_user.setdefault(h.user_id, {"correct": 0, "wrong": 0, "attempts": 0})
        st["correct"] += int(h.correct_count or 0)
        st["wrong"] += int(h.wrong_count or 0)
        st["attempts"] += int(h.correct_count or 0) + int(h.wrong_count or 0)

    entries = []
    for u in users:
        st = stats_by_user.get(u.id, {"correct": 0, "wrong": 0, "attempts": 0})
        acc = round((st["correct"] / st["attempts"]) * 100, 1) if st["attempts"] > 0 else 0.0
        eff_streak = get_effective_streak(u, today_str)
        proj = projects.get(u.active_project_id) if u.active_project_id else None
        entries.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "xp": int(u.xp or 0),
                "streak_count": eff_streak,
                "completed_today": u.last_completed_date == today_str,
                "attempts": st["attempts"],
                "accuracy": acc,
                "typology_primary": proj.typology_primary if proj else "—",
                "structural_material": proj.structural_material if proj else "—",
                "is_me": u.id == user.id,
            }
        )

    entries.sort(key=lambda r: (r["streak_count"], r["xp"], r["accuracy"]), reverse=True)
    for rank, row in enumerate(entries, start=1):
        row["rank"] = rank

    return {
        "classroom": _serialize_classroom_summary(db, classroom),
        "leaderboard": entries,
    }


@app.get("/api/classrooms/{classroom_id}/analytics")
def get_classroom_mistake_analytics(
    classroom_id: str,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only real-time mistake analytics aggregated across enrolled students."""
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="Only the owning instructor can view analytics.")

    today_str = get_taipei_today_str()
    memberships = (
        db.query(ClassroomMember)
        .filter(ClassroomMember.classroom_id == classroom_id)
        .all()
    )
    member_ids = [m.user_id for m in memberships]

    if not member_ids:
        return {
            "classroom": _serialize_classroom_summary(db, classroom),
            "summary": {
                "student_count": 0,
                "active_today_count": 0,
                "total_attempts": 0,
                "cohort_accuracy": 0.0,
                "top_weak_subject": None,
            },
            "subject_breakdown": [],
            "phase_breakdown": [],
            "top_missed_questions": [],
            "student_roster": [],
        }

    students = db.query(User).filter(User.id.in_(member_ids)).all()
    histories = (
        db.query(UserQuestionHistory)
        .filter(UserQuestionHistory.user_id.in_(member_ids))
        .all()
    )
    saved_rows = (
        db.query(SavedQuestion)
        .filter(SavedQuestion.user_id.in_(member_ids))
        .all()
    )

    q_ids = list({h.question_id for h in histories})
    q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()} if q_ids else {}
    proj_ids = [u.active_project_id for u in students if u.active_project_id]
    proj_map = {p.id: p for p in db.query(Project).filter(Project.id.in_(proj_ids)).all()} if proj_ids else {}

    bookmarks_by_q: dict[str, int] = {}
    for sv in saved_rows:
        bookmarks_by_q[sv.question_id] = bookmarks_by_q.get(sv.question_id, 0) + 1

    q_agg: dict[str, dict] = {}
    subj_agg: dict[str, dict[str, int]] = {}
    phase_agg: dict[str, dict[str, int]] = {}
    user_agg: dict[str, dict] = {}

    total_correct = 0
    total_wrong = 0

    for h in histories:
        c = int(h.correct_count or 0)
        w = int(h.wrong_count or 0)
        attempts = c + w
        if attempts <= 0:
            continue
        total_correct += c
        total_wrong += w

        q = q_map.get(h.question_id)
        if q:
            qa = q_agg.setdefault(
                q.id,
                {"question": q, "wrong": 0, "correct": 0, "attempts": 0, "students_missed": set()},
            )
            qa["wrong"] += w
            qa["correct"] += c
            qa["attempts"] += attempts
            if w > 0:
                qa["students_missed"].add(h.user_id)

            sa = subj_agg.setdefault(q.subject, {"wrong": 0, "attempts": 0})
            sa["wrong"] += w
            sa["attempts"] += attempts

            try:
                q_phases = json.loads(q.phases) if q.phases else ["S3_Plan"]
            except json.JSONDecodeError:
                q_phases = ["S3_Plan"]
            primary_phase = q_phases[0] if q_phases else "S3_Plan"
            pa = phase_agg.setdefault(primary_phase, {"wrong": 0, "attempts": 0})
            pa["wrong"] += w
            pa["attempts"] += attempts

        ua = user_agg.setdefault(
            h.user_id,
            {"correct": 0, "wrong": 0, "attempts": 0, "worst_subject": {}, "top_missed_id": None},
        )
        ua["correct"] += c
        ua["wrong"] += w
        ua["attempts"] += attempts
        if q and w > 0:
            ua["worst_subject"][q.subject] = ua["worst_subject"].get(q.subject, 0) + w

    total_attempts = total_correct + total_wrong
    cohort_accuracy = round((total_correct / total_attempts) * 100, 1) if total_attempts > 0 else 0.0

    subject_breakdown = sorted(
        [
            {
                "subject": subj,
                "wrong_count": vals["wrong"],
                "attempts": vals["attempts"],
                "error_rate": round((vals["wrong"] / vals["attempts"]) * 100, 1),
            }
            for subj, vals in subj_agg.items()
            if vals["attempts"] > 0
        ],
        key=lambda r: (r["error_rate"], r["wrong_count"]),
        reverse=True,
    )

    phase_breakdown = sorted(
        [
            {
                "phase": ph,
                "wrong_count": vals["wrong"],
                "attempts": vals["attempts"],
                "error_rate": round((vals["wrong"] / vals["attempts"]) * 100, 1),
            }
            for ph, vals in phase_agg.items()
            if vals["attempts"] > 0
        ],
        key=lambda r: (r["error_rate"], r["wrong_count"]),
        reverse=True,
    )

    top_missed = []
    for qid, qa in q_agg.items():
        if qa["wrong"] <= 0:
            continue
        q: Question = qa["question"]
        try:
            q_phases = json.loads(q.phases) if q.phases else []
        except json.JSONDecodeError:
            q_phases = []
        top_missed.append(
            {
                "question_id": q.id,
                "subject": q.subject,
                "phase": q_phases[0] if q_phases else "S3_Plan",
                "stem": q.stem,
                "answer": q.answer,
                "design_tip": q.design_tip or "",
                "wrong_count": qa["wrong"],
                "attempts": qa["attempts"],
                "error_rate": round((qa["wrong"] / qa["attempts"]) * 100, 1),
                "students_missed_count": len(qa["students_missed"]),
                "bookmark_count": bookmarks_by_q.get(q.id, 0),
            }
        )
    top_missed.sort(key=lambda r: (r["wrong_count"], r["error_rate"], r["bookmark_count"]), reverse=True)

    roster = []
    active_today = 0
    for st in students:
        if st.last_completed_date == today_str:
            active_today += 1
        ua = user_agg.get(st.id, {"correct": 0, "wrong": 0, "attempts": 0, "worst_subject": {}})
        acc = round((ua["correct"] / ua["attempts"]) * 100, 1) if ua["attempts"] > 0 else 0.0
        weakest = (
            max(ua["worst_subject"].items(), key=lambda kv: kv[1])[0]
            if ua["worst_subject"]
            else "None yet"
        )
        proj = proj_map.get(st.active_project_id) if st.active_project_id else None
        roster.append(
            {
                "user_id": st.id,
                "display_name": st.display_name,
                "username": st.username,
                "xp": int(st.xp or 0),
                "streak_count": get_effective_streak(st, today_str),
                "completed_today": st.last_completed_date == today_str,
                "attempts": ua["attempts"],
                "accuracy": acc,
                "typology_primary": proj.typology_primary if proj else "—",
                "weakest_subject": weakest,
            }
        )
    roster.sort(key=lambda r: (r["streak_count"], r["xp"]), reverse=True)

    return {
        "classroom": _serialize_classroom_summary(db, classroom),
        "summary": {
            "student_count": len(students),
            "active_today_count": active_today,
            "total_attempts": total_attempts,
            "cohort_accuracy": cohort_accuracy,
            "top_weak_subject": subject_breakdown[0]["subject"] if subject_breakdown else None,
        },
        "subject_breakdown": subject_breakdown,
        "phase_breakdown": phase_breakdown,
        "top_missed_questions": top_missed[:10],
        "student_roster": roster,
    }
