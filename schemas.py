from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


def normalize_typology_code(value: Optional[str]) -> Optional[str]:
    """Normalize typology strings like 'H-2' -> 'H2'."""
    if value is None:
        return None
    cleaned = value.strip().upper().replace("-", "")
    return cleaned or None


def normalize_structural_material(value: Optional[str]) -> str:
    """Normalize structural material strings to RC, Steel, Wood, SRC, or ALL."""
    if not value:
        return "ALL"
    cleaned = value.strip().upper()
    mapping = {
        "RC": "RC",
        "CONCRETE": "RC",
        "STEEL": "Steel",
        "SS": "Steel",
        "WOOD": "Wood",
        "TIMBER": "Wood",
        "SRC": "SRC",
        "ALL": "ALL",
    }
    return mapping.get(cleaned, "ALL")


class ProjectFeatures(BaseModel):
    """Single source of truth for the 5 boolean spatial feature flags."""

    has_mezzanine: bool = False
    has_basement_parking: bool = False
    has_atrium: bool = False
    has_mep_plant_rooms: bool = False
    requires_barrier_free_units: bool = False


class ProjectProfileBase(BaseModel):
    """Unified project profile shared by PDF parsing and manual project setup."""

    title: str = Field(..., min_length=1, examples=["中山青年共享公寓設計"])
    country: str = Field("TW", min_length=2, max_length=10, examples=["TW"])
    typology_primary: str = Field(..., examples=["H2"])
    typology_secondary: Optional[str] = Field(None, examples=["B4"])
    structural_material: str = Field("ALL", examples=["RC"])
    total_weeks: int = Field(8, ge=1, le=16)
    current_week: int = Field(1, ge=1, le=16)
    features: ProjectFeatures = Field(default_factory=ProjectFeatures)

    @field_validator("typology_primary", mode="before")
    @classmethod
    def _clean_primary(cls, v: str) -> str:
        return normalize_typology_code(v) or "H2"

    @field_validator("typology_secondary", mode="before")
    @classmethod
    def _clean_secondary(cls, v: Optional[str]) -> Optional[str]:
        return normalize_typology_code(v)

    @field_validator("structural_material", mode="before")
    @classmethod
    def _clean_material(cls, v: Optional[str]) -> str:
        return normalize_structural_material(v)


class SyllabusParseResponse(ProjectProfileBase):
    """Draft profile returned by PDF parser (plus metadata & parser warnings)."""

    project_id: Optional[str] = "ntust_coliving_01"
    file_name: str
    phase: str
    has_explicit_schedule: bool = False
    feature_flags: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    # Frontend compatibility alias
    typology: str


class ProjectCreateRequest(ProjectProfileBase):
    """Create or overwrite a project manually or after confirming a parsed PDF draft."""

    id: Optional[str] = Field(None, examples=["ntust_coliving_01"])
    create_new: bool = False


class ProjectUpdateRequest(BaseModel):
    """Partial update for adjusting week (1-8), total_weeks, typology, country, or features."""

    title: Optional[str] = None
    country: Optional[str] = Field(None, min_length=2, max_length=10)
    typology_primary: Optional[str] = None
    typology_secondary: Optional[str] = None
    structural_material: Optional[str] = None
    total_weeks: Optional[int] = Field(None, ge=1, le=16)
    current_week: Optional[int] = Field(None, ge=1, le=16)
    features: Optional[ProjectFeatures] = None

    @field_validator("typology_primary", "typology_secondary", mode="before")
    @classmethod
    def _clean_typology(cls, v: Optional[str]) -> Optional[str]:
        return normalize_typology_code(v)

    @field_validator("structural_material", mode="before")
    @classmethod
    def _clean_optional_material(cls, v: Optional[str]) -> Optional[str]:
        return normalize_structural_material(v) if v is not None else None


class ProjectOut(ProjectProfileBase):
    """Persisted project response with dynamically computed effective_week & independent day/XP."""

    id: str
    start_week: int
    start_date: str
    effective_week: int
    phase: str
    feature_flags: List[str]
    project_xp: int = 0
    project_streak: int = 0
    last_completed_date: Optional[str] = None
    completed_today: bool = False
    day_in_week: int = 1


class RegisterRequest(BaseModel):
    """Account registration payload supporting Student and Teacher roles."""

    username: str = Field(..., min_length=3, max_length=80)
    password: str = Field(..., min_length=4, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=60)
    role: str = Field("student", pattern="^(student|teacher)$")

    @field_validator("username", mode="before")
    @classmethod
    def _clean_username(cls, v: str) -> str:
        return v.strip().lower()


class LoginRequest(BaseModel):
    """Username/email + password login payload."""

    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)

    @field_validator("username", mode="before")
    @classmethod
    def _clean_login_user(cls, v: str) -> str:
        return v.strip().lower()


class ClassroomCreateRequest(BaseModel):
    """Instructor payload to create a new studio classroom & assign its design project."""

    name: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = Field(None, max_length=200)
    project_title: Optional[str] = Field(None, max_length=120)
    typology_primary: str = Field("H2")
    typology_secondary: Optional[str] = None
    structural_material: str = Field("RC")
    total_weeks: int = Field(8, ge=1, le=16)
    current_week: int = Field(1, ge=1, le=16)
    features: ProjectFeatures = Field(default_factory=ProjectFeatures)

    @field_validator("typology_primary", "typology_secondary", mode="before")
    @classmethod
    def _clean_cls_typology(cls, v: Optional[str]) -> Optional[str]:
        return normalize_typology_code(v)

    @field_validator("structural_material", mode="before")
    @classmethod
    def _clean_cls_material(cls, v: Optional[str]) -> str:
        return normalize_structural_material(v)


class ClassroomProjectUpdateRequest(BaseModel):
    """Instructor payload to update a classroom's assigned studio project parameters."""

    title: Optional[str] = Field(None, min_length=1, max_length=120)
    typology_primary: Optional[str] = None
    typology_secondary: Optional[str] = None
    structural_material: Optional[str] = None
    total_weeks: Optional[int] = Field(None, ge=1, le=16)
    current_week: Optional[int] = Field(None, ge=1, le=16)
    features: Optional[ProjectFeatures] = None

    @field_validator("typology_primary", "typology_secondary", mode="before")
    @classmethod
    def _clean_upd_typology(cls, v: Optional[str]) -> Optional[str]:
        return normalize_typology_code(v)

    @field_validator("structural_material", mode="before")
    @classmethod
    def _clean_upd_material(cls, v: Optional[str]) -> Optional[str]:
        return normalize_structural_material(v) if v is not None else None


class ClassroomJoinRequest(BaseModel):
    """Student payload to join an existing classroom via invite code."""

    join_code: str = Field(..., min_length=4, max_length=12)

    @field_validator("join_code", mode="before")
    @classmethod
    def _clean_code(cls, v: str) -> str:
        return v.strip().upper()


class ClassroomAnswerItem(BaseModel):
    """Single student answer within a classroom's shared 5-question daily set."""

    question_id: str
    selected_index: int = Field(..., ge=0, le=3)
    is_relevant: Optional[bool] = False


class ClassroomDailySubmitRequest(BaseModel):
    """Student submission for today's shared classroom 5-question quest."""

    daily_quest_id: str
    results: List[ClassroomAnswerItem]
