from datetime import date, timedelta
import json
from pathlib import Path
import sys
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from database import SessionLocal
from engine import get_phase_for_week
from main import app, compute_effective_week
from models import Project

client = TestClient(app)
ASSIGNMENT_DIR = Path(__file__).parent / "assignment sheet"


def test_parse_pdf_zhongshan():
    pdf_path = ASSIGNMENT_DIR / "112-2 中山青年共享公寓設計.pdf"
    with pdf_path.open("rb") as f:
        res = client.post(
            "/api/syllabus/parse",
            files={"file": (pdf_path.name, f, "application/pdf")},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["title"] == "中山青年共享公寓設計"
    assert data["country"] == "TW"
    assert data["typology_primary"] == "H2"
    assert data["total_weeks"] == 8
    assert data["has_explicit_schedule"] is True
    assert data["features"]["has_mezzanine"] is True
    assert data["features"]["has_basement_parking"] is True
    assert data["features"]["has_atrium"] is True
    assert data["features"]["has_mep_plant_rooms"] is True
    assert data["features"]["requires_barrier_free_units"] is True
    print("PDF 1 (中山青年共享公寓設計) parsed:", json.dumps(data, ensure_ascii=False))


def test_parse_pdf_113_religious():
    pdf_path = ASSIGNMENT_DIR / "113設計題目一.pdf"
    with pdf_path.open("rb") as f:
        res = client.post(
            "/api/syllabus/parse",
            files={"file": (pdf_path.name, f, "application/pdf")},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["country"] == "TW"
    assert data["title"] == "神的殿堂.人世之間"
    assert data["typology_primary"] == "E"
    assert data["total_weeks"] == 8
    assert data["has_explicit_schedule"] is False
    assert data["features"]["has_mezzanine"] is False
    assert data["features"]["has_basement_parking"] is False
    assert data["features"]["requires_barrier_free_units"] is True
    assert any("未偵測到明確週次進度表" in w for w in data["warnings"])
    print("PDF 2 (113設計題目一) parsed:", json.dumps(data, ensure_ascii=False))


def test_parse_pdf_digital_fabrication_center():
    pdf_path = ASSIGNMENT_DIR / "AD4 題目二台科大數位構築中心 2024.pdf"
    with pdf_path.open("rb") as f:
        res = client.post(
            "/api/syllabus/parse",
            files={"file": (pdf_path.name, f, "application/pdf")},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["title"] == "台科大數位構築中心"
    assert data["country"] == "TW"
    assert data["typology_primary"] == "D4"
    assert data["typology_secondary"] == "C2"
    assert data["total_weeks"] == 8
    assert data["has_explicit_schedule"] is True
    assert data["features"]["has_atrium"] is True
    assert data["features"]["requires_barrier_free_units"] is True
    print("PDF 3 (台科大數位構築中心) parsed:", json.dumps(data, ensure_ascii=False))


def test_parse_pdf_guling_theater():
    pdf_path = ASSIGNMENT_DIR / "AD3 題目二 牯嶺街親子劇場設計 2023.pdf"
    with pdf_path.open("rb") as f:
        res = client.post(
            "/api/syllabus/parse",
            files={"file": (pdf_path.name, f, "application/pdf")},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["title"] == "牯嶺街親子劇場設計"
    assert data["country"] == "TW"
    assert data["typology_primary"] == "A1"
    assert data["total_weeks"] == 8
    assert data["has_explicit_schedule"] is True
    assert data["features"]["has_basement_parking"] is False
    assert data["features"]["requires_barrier_free_units"] is True
    print("PDF 4 (牯嶺街親子劇場設計) parsed:", json.dumps(data, ensure_ascii=False))


def test_manual_project_and_dynamic_week():
    create_res = client.post(
        "/api/projects",
        json={
            "id": "test_manual_proj",
            "title": "手動建立測試專案",
            "typology_primary": "H-2",
            "structural_material": "steel",
            "total_weeks": 16,
            "current_week": 2,
            "features": {"has_atrium": True},
        },
    )
    assert create_res.status_code == 200, create_res.text
    created = create_res.json()
    assert created["country"] == "TW"
    assert created["typology_primary"] == "H2"
    assert created["typology_secondary"] is None
    assert created["structural_material"] == "Steel"
    assert created["total_weeks"] == 16
    assert created["effective_week"] == 2
    assert created["phase"] == "S1_Site"
    assert created["features"] == {
        "has_mezzanine": False,
        "has_basement_parking": False,
        "has_atrium": True,
        "has_mep_plant_rooms": False,
        "requires_barrier_free_units": False,
    }

    # Verify proportional 4-phase mapping for 16-week studios
    assert get_phase_for_week(4, 16) == "S1_Site"
    assert get_phase_for_week(8, 16) == "S2_Grid"
    assert get_phase_for_week(12, 16) == "S3_Plan"
    assert get_phase_for_week(16, 16) == "S4_Detail"

    # Verify Duolingo-style automatic week progression (+7d -> week 3, +120d -> clamped at 16)
    db = SessionLocal()
    try:
        proj = db.get(Project, "test_manual_proj")
        today = date.today()
        assert compute_effective_week(proj, today=today) == 2
        assert compute_effective_week(proj, today=today + timedelta(days=7)) == 3
        assert compute_effective_week(proj, today=today + timedelta(days=120)) == 16
    finally:
        db.close()

    # Manual week, typology, and structural_material override via PATCH
    patch_res = client.patch(
        "/api/projects/test_manual_proj",
        json={"current_week": 10, "typology_primary": "A1", "structural_material": "RC"},
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["effective_week"] == 10
    assert patch_res.json()["phase"] == "S3_Plan"
    assert patch_res.json()["typology_primary"] == "A1"
    assert patch_res.json()["structural_material"] == "RC"

    # Typology catalog endpoint returns all 24 official classes
    typ_res = client.get("/api/typologies")
    assert typ_res.status_code == 200, typ_res.text
    codes = [t["code"] for t in typ_res.json()["typologies"]]
    assert len(codes) == 24
    assert {"A1", "D4", "E", "H2"}.issubset(set(codes))

    # Quest assemble without explicit week uses effective_week (10)
    quest_res = client.post("/api/quest/assemble", json={"project_id": "test_manual_proj"})
    assert quest_res.status_code == 200, quest_res.text
    assert quest_res.json()["week"] == 10
    assert quest_res.json()["phase"] == "S3_Plan"

    # Clean up test project
    db = SessionLocal()
    try:
        proj = db.get(Project, "test_manual_proj")
        if proj:
            db.delete(proj)
            db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    test_parse_pdf_zhongshan()
    test_parse_pdf_113_religious()
    test_parse_pdf_digital_fabrication_center()
    test_parse_pdf_guling_theater()
    test_manual_project_and_dynamic_week()
    print("\nALL STEP 1 PROFILE TESTS PASSED!")
