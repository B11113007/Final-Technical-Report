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
    """Persisted project response with dynamically computed effective_week."""

    id: str
    start_week: int
    start_date: str
    effective_week: int
    phase: str
    feature_flags: List[str]
