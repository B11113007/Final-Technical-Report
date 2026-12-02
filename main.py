from datetime import date, datetime, timezone
import json
from pathlib import Path
import uuid
from typing import Dict, List, Optional
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import (
    Base,
    engine as db_engine,
    ensure_project_columns,
    ensure_question_columns,
    get_db,
)
from engine import assemble_daily_quest, get_phase_for_week
from models import Project, UserQuestionHistory
from schemas import (
    ProjectCreateRequest,
    ProjectFeatures,
    ProjectOut,
    ProjectUpdateRequest,
    SyllabusParseResponse,
)
from syllabus_parser import TYPOLOGY_DISPLAY_NAMES, TYPOLOGY_ENGLISH_LABELS, parse_syllabus_pdf

Base.metadata.create_all(bind=db_engine)
ensure_project_columns()
ensure_question_columns()

app = FastAPI(
    title="StudioQuest Backend API",
    description="5-Slot Disciplinary Recommendation Engine & Unified Project Profile API",
    version="2.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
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
    is_correct: bool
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

    # Fallback when called without file (e.g., quick contract check)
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
    db: Session = Depends(get_db),
):
    """Create or save a project manually or from a confirmed PDF draft."""
    project_id = payload.id or f"proj_{uuid.uuid4().hex[:8]}"
    effective_current = min(payload.current_week, payload.total_weeks)
    today_str = date.today().isoformat()
    features_json = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    existing = db.get(Project, project_id)
    if existing:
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
        db.commit()
        db.refresh(existing)
        return _serialize_project(existing)

    new_project = Project(
        id=project_id,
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
    db: Session = Depends(get_db),
):
    """Adjust week (1-8), total_weeks, typology, country, or feature flags."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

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
        project.start_date = date.today().isoformat()
    if payload.features is not None:
        project.features = json.dumps(payload.features.model_dump(), ensure_ascii=False)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@app.post("/api/quest/assemble", response_model=QuestAssembleResponse)
def assemble_quest(payload: QuestAssembleRequest, db: Session = Depends(get_db)):
    project_id = payload.project_id or "ntust_coliving_01"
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

    result = assemble_daily_quest(
        db=db,
        project=project,
        week=target_week,
        override_features=override_features,
        override_typology=payload.typology,
        user_id=payload.user_id,
        override_material=payload.structural_material,
    )
    result["quest_id"] = f"quest_{project.id}_w{target_week}"
    return result


@app.post("/api/quest/submit")
def submit_quest(payload: QuestSubmitRequest, db: Session = Depends(get_db)):
    """Receive completed quest answers and persist user_question_history."""
    now = datetime.now(timezone.utc)
    if payload.user_id:
        proj_id = payload.project_id or "ntust_coliving_01"
        existing_rows = {
            h.question_id: h
            for h in db.query(UserQuestionHistory)
            .filter(
                UserQuestionHistory.user_id == payload.user_id,
                UserQuestionHistory.project_id == proj_id,
            )
            .all()
        }
        for item in payload.results:
            hist = existing_rows.get(item.question_id)
            if hist is None:
                hist = UserQuestionHistory(
                    user_id=payload.user_id,
                    project_id=proj_id,
                    question_id=item.question_id,
                    seen_count=1,
                    cycle_seen=1,
                    correct_count=1 if item.is_correct else 0,
                    wrong_count=0 if item.is_correct else 1,
                    is_relevant=1 if item.is_relevant else 0,
                    last_seen_at=now,
                )
                db.add(hist)
                existing_rows[item.question_id] = hist
            else:
                hist.seen_count += 1
                hist.cycle_seen += 1
                if item.is_correct:
                    hist.correct_count += 1
                else:
                    hist.wrong_count += 1
                if item.is_relevant is not None:
                    hist.is_relevant = 1 if item.is_relevant else 0
                hist.last_seen_at = now
        db.commit()

    correct_count = sum(1 for r in payload.results if r.is_correct)
    return {
        "status": "success",
        "quest_id": payload.quest_id,
        "saved_count": len(payload.results),
        "correct_count": correct_count,
        "xp_earned": correct_count * 20,
    }


@app.post("/api/projects/{project_id}/reset-history")
def reset_project_history(
    project_id: str,
    payload: Optional[ResetHistoryRequest] = None,
    db: Session = Depends(get_db),
):
    """Reset per-pool cycle_seen counters after completing a design cycle."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    query = db.query(UserQuestionHistory).filter(UserQuestionHistory.project_id == project_id)
    if payload and payload.user_id:
        query = query.filter(UserQuestionHistory.user_id == payload.user_id)
    updated = query.update({"cycle_seen": 0}, synchronize_session=False)
    db.commit()
    return {"status": "success", "project_id": project_id, "reset_rows": updated}
