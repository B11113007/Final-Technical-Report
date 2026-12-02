from datetime import date
import json
from pathlib import Path
import openpyxl

from build_phase_classified_excel import load_all_classified_questions
from database import (
    Base,
    SessionLocal,
    engine,
    ensure_project_columns,
    ensure_question_columns,
)
from import_seed import normalize_nullable
from models import Project, Question

SEED_XLSX_PATH = Path(__file__).parent / "StudioQuest_Step0_SeedData_Matrix_v2.xlsx"
SEED_SHEET = "題庫種子資料表"

PHASE_WEEKS_MAP = {
    "S1_Site": ["W1", "W2"],
    "S2_Grid": ["W3", "W4"],
    "S3_Plan": ["W5", "W6"],
    "S4_Detail": ["W7", "W8"],
    "Universal_Pool": [f"W{w}" for w in range(1, 9)],
    "General_Trivia": ["All_Time"],
}


def _load_seed_curated_tips() -> dict[str, tuple[str | None, str | None]]:
    """Preserve curated law_code_ref and design_tip from Step 0 matrix when IDs match."""
    tips: dict[str, tuple[str | None, str | None]] = {}
    if not SEED_XLSX_PATH.exists():
        return tips
    wb = openpyxl.load_workbook(SEED_XLSX_PATH, data_only=True)
    if SEED_SHEET not in wb.sheetnames:
        return tips
    ws = wb[SEED_SHEET]
    for row in ws.iter_rows(min_row=2, values_only=True):
        qid = row[0]
        if not qid:
            continue
        tips[str(qid).strip()] = (
            normalize_nullable(row[15]),
            normalize_nullable(row[16]),
        )
    return tips


def _expand_target_weeks(phases_list: list[str]) -> list[str]:
    weeks: list[str] = []
    for ph in phases_list:
        for w in PHASE_WEEKS_MAP.get(ph, []):
            if w not in weeks:
                weeks.append(w)
    return weeks or ["All_Time"]


def _fatality_for_tier(tier: str) -> str:
    if tier == "A_核心必推":
        return "高 (致命傷)"
    if tier == "C1_冷門行政":
        return "低 (細節項)"
    return "中 (修正項)"


def import_exam_bank() -> tuple[int, dict[str, int], dict[str, int]]:
    """Populate studioquest.db with all 650 vetted MOEX questions + official answers."""
    Base.metadata.create_all(bind=engine)
    ensure_project_columns()
    ensure_question_columns()

    curated_tips = _load_seed_curated_tips()
    all_by_subject, _, _ = load_all_classified_questions()

    all_questions = [q for qs in all_by_subject.values() for q in qs]
    importable = [q for q in all_questions if q["import_action"].startswith("匯入")]
    assert len(importable) == 650, f"Expected 650 importable questions, got {len(importable)}"

    by_subject: dict[str, int] = {}
    by_phase: dict[str, int] = {}

    db = SessionLocal()
    try:
        # Replace question bank cleanly while preserving user projects & history
        db.query(Question).delete()

        for q in importable:
            qid = q["id"]
            phases_list = q["phases_list"]
            typos_list = [t.strip() for t in q["typologies"].split(",") if t.strip()] or ["ALL"]
            target_weeks = _expand_target_weeks(phases_list)
            options_dict = {
                "A": q["options"][0],
                "B": q["options"][1],
                "C": q["options"][2],
                "D": q["options"][3],
            }
            seed_law, seed_tip = curated_tips.get(qid, (None, None))
            feature_trigger = None if q["feature_trigger"] == "-" else q["feature_trigger"]
            is_active = 0 if phases_list == ["General_Trivia"] else 1

            row = Question(
                id=qid,
                subject=q["subject"],
                year=int(q["year"]),
                question_num=int(q["qnum"]),
                stem=q["stem"],
                options=json.dumps(options_dict, ensure_ascii=False),
                answer=q["answer"],
                typologies=json.dumps(typos_list, ensure_ascii=False),
                phases=json.dumps(phases_list, ensure_ascii=False),
                target_weeks=json.dumps(target_weeks, ensure_ascii=False),
                components=json.dumps([q["subject"]], ensure_ascii=False),
                slot_role=q["slot_role"],
                feature_trigger=feature_trigger,
                task_type="MCQ",
                is_active=is_active,
                fatality_level=_fatality_for_tier(q["tier"]),
                structural_material=q["structural_material"],
                tier=q["tier"],
                law_code_ref=seed_law,
                design_tip=seed_tip or q["reason"],
            )
            db.add(row)

            by_subject[q["subject"]] = by_subject.get(q["subject"], 0) + 1
            for ph in phases_list:
                by_phase[ph] = by_phase.get(ph, 0) + 1

        # Ensure default demo project exists if fresh DB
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
    finally:
        db.close()

    return len(importable), by_subject, by_phase


if __name__ == "__main__":
    total, subj_counts, phase_counts = import_exam_bank()
    print(f"Imported {total} curated MOEX questions with official answers into studioquest.db.")
    print("By subject:", subj_counts)
    print("By phase pool:", phase_counts)
