from datetime import date, datetime, timezone
import json
from pathlib import Path
import secrets
from typing import Dict, List, Optional
import uuid
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth import (
    COOKIE_NAME,
    clear_session_cookie,
    compute_next_streak,
    create_session,
    delete_session,
    extract_request_token,
    get_effective_streak,
    get_effective_streak_from_values,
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
    ClassroomDailyQuest,
    ClassroomMember,
    ClassroomSubmission,
    Project,
    Question,
    SavedQuestion,
    User,
    UserQuestionHistory,
)
from schemas import (
    ClassroomCreateRequest,
    ClassroomDailySubmitRequest,
    ClassroomJoinRequest,
    ClassroomProjectUpdateRequest,
    LoginRequest,
    ProjectCreateRequest,
    ProjectFeatures,
    ProjectOut,
    ProjectUpdateRequest,
    RegisterRequest,
    SyllabusParseResponse,
)
from syllabus_parser import TYPOLOGY_ENGLISH_LABELS, parse_syllabus_pdf

bootstrap_database()

app = FastAPI(
    title="StudioQuest Backend API",
    description="Authenticated 5-Slot Recommendation Engine, Cloud Storage & Classroom Analytics API",
    version="3.1.0",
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


def compute_day_in_week(start_date_str: Optional[str], today_str: Optional[str] = None) -> int:
    """Compute independent Day-in-Week (1..7) from a project's start_date."""
    ref_str = today_str or get_taipei_today_str()
    try:
        today_dt = date.fromisoformat(ref_str)
    except ValueError:
        today_dt = date.today()
    start_dt = today_dt
    if start_date_str:
        try:
            start_dt = date.fromisoformat(start_date_str)
        except ValueError:
            start_dt = today_dt
    elapsed_days = max(0, (today_dt - start_dt).days)
    return (elapsed_days % 7) + 1


def _list_personal_projects(db: Session, user: User) -> list[Project]:
    """List a student's Extra Class Practice projects, excluding classroom-assigned projects."""
    cls_proj_ids = {
        c.project_id for c in db.query(Classroom.project_id).all() if c.project_id
    }
    rows = (
        db.query(Project)
        .filter(Project.owner_id == user.id)
        .order_by(Project.created_at.asc())
        .all()
    )
    return [p for p in rows if p.id not in cls_proj_ids]


def _serialize_project(project: Project) -> ProjectOut:
    raw_features = json.loads(project.features) if project.features else {}
    features = ProjectFeatures(**raw_features)
    today_str = get_taipei_today_str()
    effective_week = compute_effective_week(project)
    total_weeks = project.total_weeks or 8
    feature_flags = [k for k, v in features.model_dump().items() if v]
    start_date_val = project.start_date or today_str
    eff_streak = get_effective_streak_from_values(
        int(project.project_streak or 0),
        project.last_completed_date,
        today_str,
    )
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
        start_date=start_date_val,
        effective_week=effective_week,
        phase=get_phase_for_week(effective_week, total_weeks),
        features=features,
        feature_flags=feature_flags,
        project_xp=int(project.project_xp or 0),
        project_streak=eff_streak,
        last_completed_date=project.last_completed_date,
        completed_today=project.last_completed_date == today_str,
        day_in_week=compute_day_in_week(start_date_val, today_str),
    )


def _get_user_classroom_xp_sum(db: Session, user_id: str) -> int:
    """Sum isolated classroom XP earned across all classrooms this user joined."""
    rows = db.query(ClassroomMember).filter(ClassroomMember.user_id == user_id).all()
    return sum(int(m.classroom_xp or 0) for m in rows)


def _serialize_user_me(db: Session, user: User) -> dict:
    """Build authenticated user profile payload from personal cloud database state."""
    today_str = get_taipei_today_str()
    personal_projects = _list_personal_projects(db, user)
    personal_ids = {p.id for p in personal_projects}
    project = (
        db.get(Project, user.active_project_id)
        if user.active_project_id and user.active_project_id in personal_ids
        else None
    )
    if project is None and personal_projects:
        project = personal_projects[0]
    saved_query = db.query(SavedQuestion).filter(
        SavedQuestion.user_id == user.id,
        SavedQuestion.classroom_id.is_(None),
    )
    if project is not None:
        saved_query = saved_query.filter(
            (SavedQuestion.project_id == project.id) | (SavedQuestion.project_id.is_(None))
        )
    saved_ids = [
        r.question_id
        for r in saved_query.order_by(SavedQuestion.created_at.desc()).all()
    ]
    personal_xp = int(user.xp or 0)
    account_total_xp = personal_xp + _get_user_classroom_xp_sum(db, user.id)
    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "xp": personal_xp,
            "total_xp": account_total_xp,
            "streak_count": get_effective_streak(user, today_str),
            "last_completed_date": user.last_completed_date,
            "completed_today": user.last_completed_date == today_str,
            "active_project_id": project.id if project else user.active_project_id,
        },
        "active_project": _serialize_project(project).model_dump() if project else None,
        "projects": [_serialize_project(p).model_dump() for p in personal_projects],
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
# AUTHENTICATION & PERSONAL CLOUD PROFILE ENDPOINTS
# =============================================================================


@app.post("/api/auth/register")
def register_account(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Create a Student or Teacher account and issue a server session token."""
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
                title=f"{payload.display_name.strip()}'s Personal Studio",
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
    """Return authenticated user identity, personal XP/streak, project, and saved IDs."""
    return _serialize_user_me(db, user)


# =============================================================================
# ISOLATED CLOUD SAVED QUESTIONS ENDPOINTS (Personal vs. Classroom Scoped)
# =============================================================================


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
        raise HTTPException(status_code=403, detail="Join this classroom to access its content.")
    return classroom


@app.get("/api/saved-questions")
def list_saved_questions(
    classroom_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return bookmarked questions strictly scoped to a Classroom or Personal Project."""
    query = db.query(SavedQuestion).filter(SavedQuestion.user_id == user.id)
    if classroom_id:
        _assert_classroom_access(db, classroom_id, user)
        query = query.filter(SavedQuestion.classroom_id == classroom_id)
    else:
        query = query.filter(SavedQuestion.classroom_id.is_(None))
        if project_id:
            query = query.filter(SavedQuestion.project_id == project_id)

    saved_rows = query.order_by(SavedQuestion.created_at.desc()).all()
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
            serialized["classroom_id"] = row.classroom_id
            serialized["project_id"] = row.project_id
            items.append(serialized)
    return {"items": items}


@app.post("/api/saved-questions/{question_id}")
def save_question_bookmark(
    question_id: str,
    classroom_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Bookmark an exam question strictly inside Personal Project or Classroom scope."""
    q = db.get(Question, question_id)
    if not q:
        raise HTTPException(status_code=404, detail=f"Question '{question_id}' not found.")

    query = db.query(SavedQuestion).filter(
        SavedQuestion.user_id == user.id,
        SavedQuestion.question_id == question_id,
    )
    effective_project_id = None
    if classroom_id:
        _assert_classroom_access(db, classroom_id, user)
        query = query.filter(SavedQuestion.classroom_id == classroom_id)
    else:
        query = query.filter(SavedQuestion.classroom_id.is_(None))
        effective_project_id = project_id
        if effective_project_id:
            query = query.filter(SavedQuestion.project_id == effective_project_id)
        else:
            query = query.filter(SavedQuestion.project_id.is_(None))

    if not query.first():
        db.add(
            SavedQuestion(
                user_id=user.id,
                question_id=question_id,
                classroom_id=classroom_id,
                project_id=effective_project_id,
            )
        )
        db.commit()
    return {
        "status": "saved",
        "question_id": question_id,
        "classroom_id": classroom_id,
        "project_id": effective_project_id,
    }


@app.delete("/api/saved-questions/{question_id}")
def delete_question_bookmark(
    question_id: str,
    classroom_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Remove a bookmarked exam question from Personal Project or Classroom scope."""
    query = db.query(SavedQuestion).filter(
        SavedQuestion.user_id == user.id,
        SavedQuestion.question_id == question_id,
    )
    if classroom_id:
        query = query.filter(SavedQuestion.classroom_id == classroom_id)
    else:
        query = query.filter(SavedQuestion.classroom_id.is_(None))
        if project_id:
            query = query.filter(SavedQuestion.project_id == project_id)
    query.delete()
    db.commit()
    return {
        "status": "removed",
        "question_id": question_id,
        "classroom_id": classroom_id,
        "project_id": project_id,
    }


@app.get("/api/saved-questions/folders")
def list_saved_question_folders(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return all saved questions grouped as Classroom and Extra Practice project folders."""
    saved_rows = (
        db.query(SavedQuestion)
        .filter(SavedQuestion.user_id == user.id)
        .order_by(SavedQuestion.created_at.desc())
        .all()
    )
    q_ids = list({row.question_id for row in saved_rows})
    q_map = (
        {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()}
        if q_ids
        else {}
    )

    member_cls_ids = [
        m.classroom_id
        for m in db.query(ClassroomMember).filter(ClassroomMember.user_id == user.id).all()
    ]
    joined_classrooms = (
        db.query(Classroom)
        .filter(Classroom.id.in_(member_cls_ids))
        .order_by(Classroom.created_at.desc())
        .all()
        if member_cls_ids
        else []
    )
    personal_projects = _list_personal_projects(db, user)

    cls_items_map: dict[str, list[dict]] = {c.id: [] for c in joined_classrooms}
    proj_items_map: dict[str, list[dict]] = {p.id: [] for p in personal_projects}
    general_items: list[dict] = []

    for row in saved_rows:
        q = q_map.get(row.question_id)
        if not q:
            continue
        serialized = _serialize_question(q, q.slot_role or "Saved_Review")
        serialized["saved_at"] = row.created_at.isoformat() if row.created_at else None
        serialized["classroom_id"] = row.classroom_id
        serialized["project_id"] = row.project_id

        if row.classroom_id and row.classroom_id in cls_items_map:
            cls_items_map[row.classroom_id].append(serialized)
        elif not row.classroom_id and row.project_id and row.project_id in proj_items_map:
            proj_items_map[row.project_id].append(serialized)
        else:
            general_items.append(serialized)

    folders = []
    for c in joined_classrooms:
        folders.append(
            {
                "folder_id": f"cls:{c.id}",
                "kind": "classroom",
                "classroom_id": c.id,
                "project_id": None,
                "name": c.name,
                "subtitle": c.join_code,
                "items": cls_items_map[c.id],
            }
        )
    for p in personal_projects:
        folders.append(
            {
                "folder_id": f"proj:{p.id}",
                "kind": "project",
                "classroom_id": None,
                "project_id": p.id,
                "name": p.title,
                "subtitle": f"{p.typology_primary} · {p.structural_material}",
                "items": proj_items_map[p.id],
            }
        )
    if general_items:
        folders.append(
            {
                "folder_id": "general",
                "kind": "general",
                "classroom_id": None,
                "project_id": None,
                "name": "General Saved",
                "subtitle": "Other Practice",
                "items": general_items,
            }
        )

    total_count = sum(len(f["items"]) for f in folders)
    return {"total_count": total_count, "folders": folders}


# =============================================================================
# TYPOLOGIES, SYLLABUS PARSER & PERSONAL PROJECT PROFILE ENDPOINTS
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


@app.get("/api/projects")
def list_my_projects(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """List all Extra Class Practice projects owned by the authenticated user."""
    personal_projects = _list_personal_projects(db, user)
    return {
        "active_project_id": user.active_project_id,
        "projects": [_serialize_project(p).model_dump() for p in personal_projects],
    }


@app.post("/api/projects", response_model=ProjectOut)
def create_or_confirm_project(
    payload: ProjectCreateRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Create a new Extra Practice project (create_new=True) or update an existing personal project."""
    effective_current = min(payload.current_week, payload.total_weeks)
    today_str = get_taipei_today_str()
    features_json = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    if payload.create_new:
        project_id = f"proj_{uuid.uuid4().hex[:8]}"
        existing = None
    else:
        project_id = payload.id or (user.active_project_id if user and user.active_project_id else f"proj_{uuid.uuid4().hex[:8]}")
        existing = db.get(Project, project_id)
        if existing and user and existing.owner_id and existing.owner_id != user.id:
            project_id = f"proj_{uuid.uuid4().hex[:8]}"
            existing = None

    if existing:
        if user and not existing.owner_id:
            existing.owner_id = user.id
        week_changed = effective_current != existing.current_week
        existing.title = payload.title
        existing.country = payload.country
        existing.typology_primary = payload.typology_primary
        existing.typology_secondary = payload.typology_secondary
        existing.structural_material = payload.structural_material
        existing.total_weeks = payload.total_weeks
        existing.current_week = effective_current
        if week_changed or not existing.start_date:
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
        project_xp=0,
        project_streak=0,
        last_completed_date=None,
    )
    db.add(new_project)
    if user:
        user.active_project_id = new_project.id
    db.commit()
    db.refresh(new_project)
    return _serialize_project(new_project)


@app.post("/api/projects/{project_id}/activate", response_model=ProjectOut)
def activate_project(
    project_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Switch the student's active Extra Class Practice project."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if project.owner_id and project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this project.")
    is_cls_proj = db.query(Classroom).filter(Classroom.project_id == project_id).first() is not None
    if is_cls_proj:
        raise HTTPException(status_code=400, detail="Classroom projects belong to Classroom Space.")
    user.active_project_id = project.id
    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@app.delete("/api/projects/{project_id}")
def delete_personal_project(
    project_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Delete an Extra Class Practice project owned by the current student."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this project.")
    if db.query(Classroom).filter(Classroom.project_id == project_id).first():
        raise HTTPException(status_code=400, detail="Cannot delete an instructor-assigned classroom project here.")

    db.query(UserQuestionHistory).filter(
        UserQuestionHistory.user_id == user.id,
        UserQuestionHistory.project_id == project_id,
    ).delete(synchronize_session=False)
    db.query(SavedQuestion).filter(
        SavedQuestion.user_id == user.id,
        SavedQuestion.classroom_id.is_(None),
        SavedQuestion.project_id == project_id,
    ).delete(synchronize_session=False)
    db.delete(project)
    db.flush()

    remaining = _list_personal_projects(db, user)
    if user.active_project_id == project_id:
        user.active_project_id = remaining[0].id if remaining else None
    db.commit()
    return {
        "status": "deleted",
        "project_id": project_id,
        "active_project_id": user.active_project_id,
    }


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
# PERSONAL 5-SLOT DAILY QUEST (Completely Isolated From Classrooms)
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
    """Grade personal quest answers server-side; never alters classroom streaks or analytics."""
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
    today_str = get_taipei_today_str()

    if user is not None:
        user.xp = int(user.xp or 0) + xp_earned
        total_xp = user.xp
        streak_count, streak_incremented = update_user_streak(user, today_str)

    project_xp = xp_earned
    project_streak = 0
    project_streak_incremented = False
    proj_obj = db.get(Project, proj_id) if proj_id else None
    is_cls_proj = (
        db.query(Classroom).filter(Classroom.project_id == proj_id).first() is not None
        if proj_id
        else False
    )
    if proj_obj is not None and not is_cls_proj:
        proj_obj.project_xp = int(proj_obj.project_xp or 0) + xp_earned
        project_xp = proj_obj.project_xp
        next_ps, next_pd, project_streak_incremented = compute_next_streak(
            proj_obj.project_streak,
            proj_obj.last_completed_date,
            today_str,
        )
        proj_obj.project_streak = next_ps
        proj_obj.last_completed_date = next_pd
        project_streak = next_ps

    if effective_user_id or user is not None or proj_obj is not None:
        db.commit()

    account_total_xp = (
        int(user.xp or 0) + _get_user_classroom_xp_sum(db, user.id)
        if user is not None
        else total_xp
    )

    return {
        "status": "success",
        "quest_id": payload.quest_id,
        "project_id": proj_id,
        "saved_count": len(graded_results),
        "correct_count": correct_count,
        "xp_earned": xp_earned,
        "total_xp": total_xp,
        "account_total_xp": account_total_xp,
        "streak_count": streak_count,
        "streak_incremented": streak_incremented,
        "project_xp": project_xp,
        "project_streak": project_streak,
        "project_streak_incremented": project_streak_incremented,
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
# CLASSROOM COMMUNITY, SHARED DAILY 5-Q QUEST & TEACHER ANALYTICS
# =============================================================================


def _ensure_classroom_project(db: Session, classroom: Classroom) -> Project:
    """Guarantee every classroom has an associated teacher-configured Project."""
    proj = db.get(Project, classroom.project_id) if classroom.project_id else None
    if proj is not None:
        return proj
    today_str = get_taipei_today_str()
    default_features = {
        "has_mezzanine": False,
        "has_basement_parking": True,
        "has_atrium": True,
        "has_mep_plant_rooms": False,
        "requires_barrier_free_units": True,
    }
    proj = Project(
        id=f"proj_{classroom.id}",
        owner_id=classroom.teacher_id,
        title=f"{classroom.name} Studio Project",
        country="TW",
        typology_primary="H2",
        typology_secondary=None,
        structural_material="RC",
        current_week=1,
        total_weeks=8,
        start_week=1,
        start_date=today_str,
        features=json.dumps(default_features, ensure_ascii=False),
    )
    db.add(proj)
    classroom.project_id = proj.id
    db.commit()
    db.refresh(proj)
    return proj


def _get_or_create_daily_quest(
    db: Session,
    classroom: Classroom,
    force_new: bool = False,
) -> tuple[ClassroomDailyQuest, Project, list[dict]]:
    """Fetch today's shared 5-Q set for a classroom, or generate a uniform 5-Q set."""
    today_str = get_taipei_today_str()
    proj = _ensure_classroom_project(db, classroom)

    existing_today = (
        db.query(ClassroomDailyQuest)
        .filter(
            ClassroomDailyQuest.classroom_id == classroom.id,
            ClassroomDailyQuest.quest_date == today_str,
        )
        .order_by(ClassroomDailyQuest.set_number.desc())
        .all()
    )

    daily_quest = existing_today[0] if (existing_today and not force_new) else None

    if daily_quest is None:
        next_set = (existing_today[0].set_number + 1) if existing_today else 1
        exclude_ids: set[str] = set()
        for prev in existing_today:
            try:
                exclude_ids.update(json.loads(prev.question_ids or "[]"))
            except json.JSONDecodeError:
                pass

        target_week = compute_effective_week(proj)
        target_phase = get_phase_for_week(target_week, proj.total_weeks or 8)
        assembled = assemble_daily_quest(
            db=db,
            project=proj,
            week=target_week,
            user_id=None,  # Uniform cohort selection (same 5 questions for everyone in class)
            exclude_ids=exclude_ids,
        )
        q_ids = [q["id"] for q in assembled["questions"]]
        daily_quest = ClassroomDailyQuest(
            id=f"cdq_{classroom.id}_{today_str}_{next_set}",
            classroom_id=classroom.id,
            quest_date=today_str,
            set_number=next_set,
            week=target_week,
            phase=target_phase,
            question_ids=json.dumps(q_ids),
        )
        db.add(daily_quest)
        db.commit()
        db.refresh(daily_quest)

    try:
        q_ids = json.loads(daily_quest.question_ids or "[]")
    except json.JSONDecodeError:
        q_ids = []

    q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(q_ids)).all()} if q_ids else {}
    slot_roles = [
        "Slot_1_Law_Focus",
        "Slot_2_Construction_Focus",
        "Slot_3_MEP_Context",
        "Slot_4_Structure_Intuition",
        "Slot_5_Practical_Trivia",
    ]
    serialized_questions = []
    for idx, qid in enumerate(q_ids):
        q = q_map.get(qid)
        if q:
            role_label = slot_roles[idx] if idx < len(slot_roles) else "Slot_5_Practical_Trivia"
            serialized_questions.append(_serialize_question(q, role_label))

    return daily_quest, proj, serialized_questions


def _serialize_classroom_summary(db: Session, classroom: Classroom) -> dict:
    teacher = db.get(User, classroom.teacher_id)
    proj = _ensure_classroom_project(db, classroom)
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
        "project": _serialize_project(proj).model_dump(),
        "created_at": classroom.created_at.isoformat() if classroom.created_at else None,
    }


@app.post("/api/classrooms")
def create_classroom(
    payload: ClassroomCreateRequest,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only endpoint to create a classroom & assign its design project."""
    classroom_id = f"cls_{uuid.uuid4().hex[:8]}"
    proj_id = f"proj_{classroom_id}"
    today_str = get_taipei_today_str()
    effective_current = min(payload.current_week, payload.total_weeks)

    proj = Project(
        id=proj_id,
        owner_id=teacher.id,
        title=(payload.project_title or f"{payload.name.strip()} Studio Project").strip(),
        country="TW",
        typology_primary=payload.typology_primary or "H2",
        typology_secondary=payload.typology_secondary,
        structural_material=payload.structural_material or "RC",
        current_week=effective_current,
        total_weeks=payload.total_weeks,
        start_week=effective_current,
        start_date=today_str,
        features=json.dumps(payload.features.model_dump(), ensure_ascii=False),
    )
    db.add(proj)

    classroom = Classroom(
        id=classroom_id,
        name=payload.name.strip(),
        description=(payload.description or "").strip(),
        join_code=_generate_join_code(db),
        teacher_id=teacher.id,
        project_id=proj_id,
    )
    db.add(classroom)
    db.commit()
    db.refresh(classroom)

    # Pre-generate Set #1 of today's uniform 5-Q classroom quest
    _get_or_create_daily_quest(db, classroom, force_new=False)
    return _serialize_classroom_summary(db, classroom)


@app.patch("/api/classrooms/{classroom_id}/project")
def update_classroom_project(
    classroom_id: str,
    payload: ClassroomProjectUpdateRequest,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only endpoint to configure or adjust a classroom's studio project."""
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="Only the owning instructor can update this classroom project.")

    proj = _ensure_classroom_project(db, classroom)
    if payload.title is not None:
        proj.title = payload.title.strip()
    if payload.typology_primary is not None:
        proj.typology_primary = payload.typology_primary
    if payload.typology_secondary is not None:
        proj.typology_secondary = payload.typology_secondary
    if payload.structural_material is not None:
        proj.structural_material = payload.structural_material
    if payload.total_weeks is not None:
        proj.total_weeks = payload.total_weeks
    if payload.current_week is not None:
        clamped = min(payload.current_week, proj.total_weeks)
        proj.current_week = clamped
        proj.start_week = clamped
        proj.start_date = get_taipei_today_str()
    if payload.features is not None:
        proj.features = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    db.commit()
    return _serialize_classroom_summary(db, classroom)


@app.get("/api/classrooms")
def list_my_classrooms(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """List classrooms owned by this teacher or joined by this student."""
    today_str = get_taipei_today_str()
    member_map: dict[str, ClassroomMember] = {}
    if user.role == "teacher":
        rows = (
            db.query(Classroom)
            .filter(Classroom.teacher_id == user.id)
            .order_by(Classroom.created_at.desc())
            .all()
        )
    else:
        memberships = db.query(ClassroomMember).filter(ClassroomMember.user_id == user.id).all()
        member_map = {m.classroom_id: m for m in memberships}
        member_cls_ids = list(member_map.keys())
        rows = (
            db.query(Classroom)
            .filter(Classroom.id.in_(member_cls_ids))
            .order_by(Classroom.created_at.desc())
            .all()
            if member_cls_ids
            else []
        )
    summaries = []
    for c in rows:
        item = _serialize_classroom_summary(db, c)
        if user.role != "teacher":
            m = member_map.get(c.id)
            item["my_classroom_xp"] = int(m.classroom_xp or 0) if m else 0
            item["my_classroom_streak"] = (
                get_effective_streak_from_values(m.classroom_streak, m.last_completed_date, today_str)
                if m
                else 0
            )
        summaries.append(item)
    return {"classrooms": summaries}


@app.delete("/api/classrooms/{classroom_id}")
def delete_classroom(
    classroom_id: str,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only endpoint to delete a classroom and cascade its cohort records."""
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="Only the owning instructor can delete this classroom.")

    cls_proj_id = classroom.project_id
    db.query(ClassroomSubmission).filter(ClassroomSubmission.classroom_id == classroom_id).delete(synchronize_session=False)
    db.query(ClassroomDailyQuest).filter(ClassroomDailyQuest.classroom_id == classroom_id).delete(synchronize_session=False)
    db.query(ClassroomMember).filter(ClassroomMember.classroom_id == classroom_id).delete(synchronize_session=False)
    db.query(SavedQuestion).filter(SavedQuestion.classroom_id == classroom_id).delete(synchronize_session=False)
    db.delete(classroom)
    db.flush()

    if cls_proj_id:
        still_used = db.query(Classroom).filter(Classroom.project_id == cls_proj_id).first()
        if not still_used:
            db.query(UserQuestionHistory).filter(UserQuestionHistory.project_id == cls_proj_id).delete(synchronize_session=False)
            db.query(User).filter(User.active_project_id == cls_proj_id).update(
                {"active_project_id": None}, synchronize_session=False
            )
            cls_proj = db.get(Project, cls_proj_id)
            if cls_proj:
                db.delete(cls_proj)

    db.commit()
    return {"status": "deleted", "classroom_id": classroom_id}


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
        db.add(
            ClassroomMember(
                classroom_id=classroom.id,
                user_id=user.id,
                classroom_xp=0,
                classroom_streak=0,
                last_completed_date=None,
            )
        )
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


@app.get("/api/classrooms/{classroom_id}/daily-quest")
def get_classroom_daily_quest(
    classroom_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return today's uniform 5-question classroom quest and whether user already completed it."""
    classroom = _assert_classroom_access(db, classroom_id, user)
    today_str = get_taipei_today_str()
    daily_quest, proj, questions = _get_or_create_daily_quest(db, classroom, force_new=False)

    member = (
        db.query(ClassroomMember)
        .filter(
            ClassroomMember.classroom_id == classroom_id,
            ClassroomMember.user_id == user.id,
        )
        .first()
    )
    submission = (
        db.query(ClassroomSubmission)
        .filter(
            ClassroomSubmission.classroom_id == classroom_id,
            ClassroomSubmission.daily_quest_id == daily_quest.id,
            ClassroomSubmission.user_id == user.id,
        )
        .first()
    )

    my_sub_payload = None
    if submission:
        try:
            details = json.loads(submission.details_json or "[]")
        except json.JSONDecodeError:
            details = []
        my_sub_payload = {
            "submission_id": submission.id,
            "score": submission.score,
            "total_questions": submission.total_questions,
            "xp_earned": submission.xp_earned,
            "submitted_at": submission.submitted_at.isoformat() if submission.submitted_at else None,
            "details": details,
        }

    saved_ids = [
        r.question_id
        for r in db.query(SavedQuestion)
        .filter(SavedQuestion.user_id == user.id, SavedQuestion.classroom_id == classroom_id)
        .all()
    ]

    return {
        "classroom": _serialize_classroom_summary(db, classroom),
        "daily_quest_id": daily_quest.id,
        "quest_date": daily_quest.quest_date,
        "set_number": daily_quest.set_number,
        "week": daily_quest.week,
        "phase": daily_quest.phase,
        "project": _serialize_project(proj).model_dump(),
        "questions": questions,
        "already_submitted": submission is not None,
        "my_submission": my_sub_payload,
        "classroom_xp": int(member.classroom_xp or 0) if member else 0,
        "classroom_streak": (
            get_effective_streak_from_values(member.classroom_streak, member.last_completed_date, today_str)
            if member
            else 0
        ),
        "completed_today": (member.last_completed_date == today_str) if member else False,
        "saved_question_ids": saved_ids,
    }


@app.post("/api/classrooms/{classroom_id}/daily-quest/submit")
def submit_classroom_daily_quest(
    classroom_id: str,
    payload: ClassroomDailySubmitRequest,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Grade & lock a student's submission for today's shared classroom 5-Q quest (max 1x/set)."""
    classroom = _assert_classroom_access(db, classroom_id, user)
    member = (
        db.query(ClassroomMember)
        .filter(
            ClassroomMember.classroom_id == classroom_id,
            ClassroomMember.user_id == user.id,
        )
        .first()
    )
    if not member:
        raise HTTPException(status_code=403, detail="Only enrolled students can submit classroom quests.")

    daily_quest = db.get(ClassroomDailyQuest, payload.daily_quest_id)
    if not daily_quest or daily_quest.classroom_id != classroom_id:
        raise HTTPException(status_code=404, detail="Daily classroom quest not found.")

    dup = (
        db.query(ClassroomSubmission)
        .filter(
            ClassroomSubmission.classroom_id == classroom_id,
            ClassroomSubmission.daily_quest_id == daily_quest.id,
            ClassroomSubmission.user_id == user.id,
        )
        .first()
    )
    if dup:
        raise HTTPException(
            status_code=409,
            detail="You have already completed today's classroom quest. Practice freely in Personal Mode!",
        )

    try:
        expected_q_ids = json.loads(daily_quest.question_ids or "[]")
    except json.JSONDecodeError:
        expected_q_ids = []

    q_map = {q.id: q for q in db.query(Question).filter(Question.id.in_(expected_q_ids)).all()} if expected_q_ids else {}
    option_keys = ["A", "B", "C", "D"]
    now = datetime.now(timezone.utc)
    today_str = get_taipei_today_str()

    # Keep history isolated under classroom.project_id
    cls_proj_id = classroom.project_id or f"proj_{classroom_id}"
    existing_hist = {
        h.question_id: h
        for h in db.query(UserQuestionHistory)
        .filter(
            UserQuestionHistory.user_id == user.id,
            UserQuestionHistory.project_id == cls_proj_id,
        )
        .all()
    }

    details = []
    score = 0
    for item in payload.results:
        if expected_q_ids and item.question_id not in expected_q_ids:
            continue
        q = q_map.get(item.question_id)
        if not q:
            continue
        corr_idx = option_keys.index(q.answer) if q.answer in option_keys else 0
        is_ok = item.selected_index == corr_idx
        if is_ok:
            score += 1
        details.append(
            {
                "question_id": q.id,
                "selected_index": item.selected_index,
                "selected_letter": option_keys[item.selected_index],
                "correct_index": corr_idx,
                "correct_letter": option_keys[corr_idx],
                "is_correct": is_ok,
            }
        )

        hist = existing_hist.get(q.id)
        if hist is None:
            hist = UserQuestionHistory(
                user_id=user.id,
                project_id=cls_proj_id,
                question_id=q.id,
                seen_count=1,
                cycle_seen=1,
                correct_count=1 if is_ok else 0,
                wrong_count=0 if is_ok else 1,
                is_relevant=1 if item.is_relevant else 0,
                last_seen_at=now,
            )
            db.add(hist)
            existing_hist[q.id] = hist
        else:
            hist.seen_count += 1
            hist.cycle_seen += 1
            if is_ok:
                hist.correct_count += 1
            else:
                hist.wrong_count += 1
            hist.last_seen_at = now

    xp_earned = score * 20
    sub = ClassroomSubmission(
        id=f"csub_{uuid.uuid4().hex[:10]}",
        classroom_id=classroom_id,
        daily_quest_id=daily_quest.id,
        user_id=user.id,
        quest_date=daily_quest.quest_date,
        set_number=daily_quest.set_number,
        week=daily_quest.week,
        phase=daily_quest.phase,
        score=score,
        total_questions=len(details),
        xp_earned=xp_earned,
        details_json=json.dumps(details, ensure_ascii=False),
        submitted_at=now,
    )
    db.add(sub)

    member.classroom_xp = int(member.classroom_xp or 0) + xp_earned
    next_streak, next_date, streak_inc = compute_next_streak(
        member.classroom_streak, member.last_completed_date, today_str
    )
    member.classroom_streak = next_streak
    member.last_completed_date = next_date

    db.commit()

    account_total_xp = int(user.xp or 0) + _get_user_classroom_xp_sum(db, user.id)

    return {
        "status": "success",
        "submission_id": sub.id,
        "daily_quest_id": daily_quest.id,
        "score": score,
        "total_questions": len(details),
        "xp_earned": xp_earned,
        "classroom_xp": member.classroom_xp,
        "classroom_streak": member.classroom_streak,
        "account_total_xp": account_total_xp,
        "streak_incremented": streak_inc,
        "details": details,
    }


@app.post("/api/classrooms/{classroom_id}/daily-quest/publish")
def publish_new_classroom_quest(
    classroom_id: str,
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Instructor-only endpoint to publish a fresh 5-Q cohort set immediately."""
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="Only the owning instructor can publish sets.")

    daily_quest, proj, questions = _get_or_create_daily_quest(db, classroom, force_new=True)
    return {
        "status": "published",
        "daily_quest_id": daily_quest.id,
        "quest_date": daily_quest.quest_date,
        "set_number": daily_quest.set_number,
        "week": daily_quest.week,
        "phase": daily_quest.phase,
        "project": _serialize_project(proj).model_dump(),
        "questions": questions,
    }


@app.get("/api/classrooms/{classroom_id}/leaderboard")
def get_classroom_leaderboard(
    classroom_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Return isolated Classroom Streak & XP rankings strictly from classroom submissions."""
    classroom = _assert_classroom_access(db, classroom_id, user)
    today_str = get_taipei_today_str()
    proj = _ensure_classroom_project(db, classroom)

    memberships = (
        db.query(ClassroomMember)
        .filter(ClassroomMember.classroom_id == classroom_id)
        .all()
    )
    if not memberships:
        return {
            "classroom": _serialize_classroom_summary(db, classroom),
            "leaderboard": [],
        }

    member_ids = [m.user_id for m in memberships]
    users = {u.id: u for u in db.query(User).filter(User.id.in_(member_ids)).all()}
    submissions = (
        db.query(ClassroomSubmission)
        .filter(ClassroomSubmission.classroom_id == classroom_id)
        .all()
    )

    stats_by_user: dict[str, dict[str, int]] = {}
    for s in submissions:
        st = stats_by_user.setdefault(s.user_id, {"correct": 0, "total": 0, "sets": 0})
        st["correct"] += int(s.score or 0)
        st["total"] += int(s.total_questions or 0)
        st["sets"] += 1

    entries = []
    for m in memberships:
        u = users.get(m.user_id)
        if not u:
            continue
        st = stats_by_user.get(u.id, {"correct": 0, "total": 0, "sets": 0})
        acc = round((st["correct"] / st["total"]) * 100, 1) if st["total"] > 0 else 0.0
        eff_streak = get_effective_streak_from_values(m.classroom_streak, m.last_completed_date, today_str)
        entries.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "xp": int(m.classroom_xp or 0),
                "streak_count": eff_streak,
                "completed_today": m.last_completed_date == today_str,
                "submissions_count": st["sets"],
                "attempts": st["total"],
                "accuracy": acc,
                "typology_primary": proj.typology_primary,
                "structural_material": proj.structural_material,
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
    """Instructor-only real-time classroom analytics, today's 5-Q breakdown & submission drill-down."""
    classroom = db.get(Classroom, classroom_id)
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if classroom.teacher_id != teacher.id:
        raise HTTPException(status_code=403, detail="Only the owning instructor can view analytics.")

    today_str = get_taipei_today_str()
    daily_quest, _proj, _today_qs = _get_or_create_daily_quest(db, classroom, force_new=False)

    memberships = (
        db.query(ClassroomMember)
        .filter(ClassroomMember.classroom_id == classroom_id)
        .all()
    )
    member_ids = [m.user_id for m in memberships]
    member_map = {m.user_id: m for m in memberships}

    if not member_ids:
        return {
            "classroom": _serialize_classroom_summary(db, classroom),
            "summary": {
                "student_count": 0,
                "completed_today_count": 0,
                "completion_rate": 0.0,
                "at_risk_count": 0,
                "top_bookmarked": None,
            },
            "today_quest": {
                "daily_quest_id": daily_quest.id,
                "quest_date": daily_quest.quest_date,
                "set_number": daily_quest.set_number,
                "week": daily_quest.week,
                "phase": daily_quest.phase,
                "submissions_count": 0,
                "questions": [],
            },
            "subject_breakdown": [],
            "top_missed_questions": [],
            "recent_submissions": [],
        }

    users = {u.id: u for u in db.query(User).filter(User.id.in_(member_ids)).all()}
    submissions = (
        db.query(ClassroomSubmission)
        .filter(
            ClassroomSubmission.classroom_id == classroom_id,
            ClassroomSubmission.user_id.in_(member_ids),
        )
        .order_by(ClassroomSubmission.submitted_at.desc())
        .all()
    )
    saved_rows = (
        db.query(SavedQuestion)
        .filter(
            SavedQuestion.classroom_id == classroom_id,
            SavedQuestion.user_id.in_(member_ids),
        )
        .all()
    )

    # Gather all question IDs referenced across today's quest, submissions, and bookmarks
    try:
        today_q_ids = json.loads(daily_quest.question_ids or "[]")
    except json.JSONDecodeError:
        today_q_ids = []

    referenced_q_ids = set(today_q_ids)
    for sv in saved_rows:
        referenced_q_ids.add(sv.question_id)

    parsed_submissions: list[tuple[ClassroomSubmission, list[dict]]] = []
    for sub in submissions:
        try:
            det = json.loads(sub.details_json or "[]")
        except json.JSONDecodeError:
            det = []
        parsed_submissions.append((sub, det))
        for d in det:
            if d.get("question_id"):
                referenced_q_ids.add(d["question_id"])

    q_map = (
        {q.id: q for q in db.query(Question).filter(Question.id.in_(list(referenced_q_ids))).all()}
        if referenced_q_ids
        else {}
    )

    bookmarks_by_q: dict[str, int] = {}
    for sv in saved_rows:
        bookmarks_by_q[sv.question_id] = bookmarks_by_q.get(sv.question_id, 0) + 1

    top_bookmarked = None
    if bookmarks_by_q:
        top_qid, top_bm_count = max(bookmarks_by_q.items(), key=lambda kv: kv[1])
        top_q_obj = q_map.get(top_qid)
        if top_q_obj:
            top_bookmarked = {
                "question_id": top_q_obj.id,
                "subject": top_q_obj.subject,
                "stem": top_q_obj.stem,
                "count": top_bm_count,
            }

    # Aggregate subject errors, top missed questions, and today's 5-Q option distribution
    subj_agg: dict[str, dict[str, int]] = {}
    q_agg: dict[str, dict] = {}
    today_opt_counts: dict[str, dict[str, int]] = {
        qid: {"A": 0, "B": 0, "C": 0, "D": 0} for qid in today_q_ids
    }
    today_q_stats: dict[str, dict[str, int]] = {
        qid: {"wrong": 0, "attempts": 0} for qid in today_q_ids
    }

    today_completed_users: set[str] = set()
    today_sub_count = 0

    recent_submissions = []
    for sub, det in parsed_submissions:
        u = users.get(sub.user_id)
        if sub.daily_quest_id == daily_quest.id:
            today_completed_users.add(sub.user_id)
            today_sub_count += 1

        enriched_details = []
        for d in det:
            qid = d.get("question_id")
            q = q_map.get(qid)
            is_ok = bool(d.get("is_correct"))
            sel_letter = d.get("selected_letter") or "?"

            if q:
                sa = subj_agg.setdefault(q.subject, {"wrong": 0, "attempts": 0})
                sa["attempts"] += 1
                if not is_ok:
                    sa["wrong"] += 1

                qa = q_agg.setdefault(
                    q.id,
                    {"question": q, "wrong": 0, "attempts": 0},
                )
                qa["attempts"] += 1
                if not is_ok:
                    qa["wrong"] += 1

            if sub.daily_quest_id == daily_quest.id and qid in today_opt_counts:
                if sel_letter in today_opt_counts[qid]:
                    today_opt_counts[qid][sel_letter] += 1
                today_q_stats[qid]["attempts"] += 1
                if not is_ok:
                    today_q_stats[qid]["wrong"] += 1

            enriched_details.append(
                {
                    "question_id": qid,
                    "subject": q.subject if q else "",
                    "stem": q.stem if q else "",
                    "selected_index": d.get("selected_index"),
                    "selected_letter": sel_letter,
                    "correct_index": d.get("correct_index"),
                    "correct_letter": d.get("correct_letter") or (q.answer if q else "?"),
                    "is_correct": is_ok,
                }
            )

        recent_submissions.append(
            {
                "submission_id": sub.id,
                "user_id": sub.user_id,
                "display_name": u.display_name if u else sub.user_id,
                "username": u.username if u else "",
                "quest_date": sub.quest_date,
                "set_number": sub.set_number,
                "week": sub.week,
                "phase": sub.phase,
                "score": sub.score,
                "total_questions": sub.total_questions,
                "xp_earned": sub.xp_earned,
                "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
                "details": enriched_details,
            }
        )

    at_risk_count = 0
    for uid in member_ids:
        m = member_map.get(uid)
        eff_st = get_effective_streak_from_values(m.classroom_streak, m.last_completed_date, today_str) if m else 0
        if eff_st == 0 and uid not in today_completed_users:
            at_risk_count += 1

    student_count = len(member_ids)
    completed_today_count = len(today_completed_users)
    completion_rate = round((completed_today_count / student_count) * 100, 1) if student_count > 0 else 0.0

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

    top_missed = []
    for qid, qa in q_agg.items():
        if qa["wrong"] <= 0:
            continue
        q: Question = qa["question"]
        top_missed.append(
            {
                "question_id": q.id,
                "subject": q.subject,
                "stem": q.stem,
                "answer": q.answer,
                "design_tip": q.design_tip or "",
                "wrong_count": qa["wrong"],
                "attempts": qa["attempts"],
                "error_rate": round((qa["wrong"] / qa["attempts"]) * 100, 1),
                "bookmark_count": bookmarks_by_q.get(q.id, 0),
            }
        )
    top_missed.sort(key=lambda r: (r["wrong_count"], r["error_rate"], r["bookmark_count"]), reverse=True)

    today_questions_breakdown = []
    for qid in today_q_ids:
        q = q_map.get(qid)
        if not q:
            continue
        st = today_q_stats[qid]
        att = st["attempts"]
        w = st["wrong"]
        today_questions_breakdown.append(
            {
                "question_id": q.id,
                "subject": q.subject,
                "stem": q.stem,
                "answer": q.answer,
                "design_tip": q.design_tip or "",
                "option_counts": today_opt_counts[qid],
                "attempts": att,
                "wrong_count": w,
                "error_rate": round((w / att) * 100, 1) if att > 0 else 0.0,
            }
        )

    return {
        "classroom": _serialize_classroom_summary(db, classroom),
        "summary": {
            "student_count": student_count,
            "completed_today_count": completed_today_count,
            "completion_rate": completion_rate,
            "at_risk_count": at_risk_count,
            "top_bookmarked": top_bookmarked,
        },
        "today_quest": {
            "daily_quest_id": daily_quest.id,
            "quest_date": daily_quest.quest_date,
            "set_number": daily_quest.set_number,
            "week": daily_quest.week,
            "phase": daily_quest.phase,
            "submissions_count": today_sub_count,
            "questions": today_questions_breakdown,
        },
        "subject_breakdown": subject_breakdown,
        "top_missed_questions": top_missed[:10],
        "recent_submissions": recent_submissions[:50],
    }
