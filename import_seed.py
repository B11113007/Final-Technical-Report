from datetime import date
import json
import re
from pathlib import Path
import openpyxl
from database import Base, SessionLocal, engine, ensure_project_columns
from models import Project, Question

SEED_XLSX_PATH = Path(__file__).parent / "StudioQuest_Step0_SeedData_Matrix_v2.xlsx"
SHEET_NAME = "題庫種子資料表"


def parse_csv_list(value) -> list[str]:
    """Split a comma-separated string into a list of stripped non-empty strings."""
    if value is None:
        return []
    text = str(value).strip()
    if not text or text.lower() == "none":
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


def parse_weeks(value) -> list[str]:
    """Parse week expressions like 'W1, W2', 'W1-W8', or 'All_Time' into a list."""
    if value is None:
        return []
    text = str(value).strip()
    if not text or text.lower() == "none":
        return []
    range_match = re.fullmatch(r"W(\d+)\s*-\s*W(\d+)", text, re.IGNORECASE)
    if range_match:
        start, end = int(range_match.group(1)), int(range_match.group(2))
        return [f"W{w}" for w in range(start, end + 1)]
    return [item.strip() for item in text.split(",") if item.strip()]


def parse_stem_and_options(raw_stem: str) -> tuple[str, dict[str, str]]:
    """Separate question stem from (A)-(D) options."""
    text = str(raw_stem or "").strip()
    match = re.search(
        r"\s*\(A\)\s*(.*?)\s*\(B\)\s*(.*?)\s*\(C\)\s*(.*?)\s*\(D\)\s*(.*)$",
        text,
        re.DOTALL,
    )
    if not match:
        return text, {}
    stem = text[: match.start()].strip()
    options = {
        "A": match.group(1).strip(),
        "B": match.group(2).strip(),
        "C": match.group(3).strip(),
        "D": match.group(4).strip(),
    }
    return stem, options


def normalize_nullable(value) -> str | None:
    """Convert None or 'None' string to Python None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "none":
        return None
    return text


def import_seed_data() -> tuple[int, int]:
    """Create tables and upsert all 32 seed questions and the demo project."""
    Base.metadata.create_all(bind=engine)
    ensure_project_columns()

    wb = openpyxl.load_workbook(SEED_XLSX_PATH, data_only=True)
    ws = wb[SHEET_NAME]

    db = SessionLocal()
    question_count = 0
    try:
        for row in ws.iter_rows(min_row=2, values_only=True):
            qid = row[0]
            if not qid:
                continue

            stem, options = parse_stem_and_options(row[4])
            question_data = {
                "id": str(qid).strip(),
                "subject": str(row[1]).strip(),
                "year": int(row[2]) if row[2] is not None else None,
                "question_num": int(row[3]) if row[3] is not None else None,
                "stem": stem,
                "options": json.dumps(options, ensure_ascii=False),
                "answer": str(row[5]).strip(),
                "typologies": json.dumps(parse_csv_list(row[6]), ensure_ascii=False),
                "phases": json.dumps(parse_csv_list(row[7]), ensure_ascii=False),
                "target_weeks": json.dumps(parse_weeks(row[8]), ensure_ascii=False),
                "components": json.dumps(parse_csv_list(row[9]), ensure_ascii=False),
                "slot_role": str(row[10]).strip(),
                "feature_trigger": normalize_nullable(row[11]),
                "task_type": str(row[12]).strip(),
                "is_active": int(row[13]) if row[13] is not None else 1,
                "fatality_level": str(row[14]).strip(),
                "law_code_ref": normalize_nullable(row[15]),
                "design_tip": normalize_nullable(row[16]),
            }

            existing = db.get(Question, question_data["id"])
            if existing:
                for key, val in question_data.items():
                    setattr(existing, key, val)
            else:
                db.add(Question(**question_data))
            question_count += 1

        demo_features = {
            "has_mezzanine": True,
            "has_basement_parking": True,
            "has_atrium": True,
            "has_mep_plant_rooms": True,
            "requires_barrier_free_units": True,
        }
        demo_project_data = {
            "id": "ntust_coliving_01",
            "title": "中山青年共享公寓設計",
            "country": "TW",
            "typology_primary": "H2",
            "typology_secondary": "B4",
            "current_week": 4,
            "total_weeks": 8,
            "start_week": 4,
            "start_date": date.today().isoformat(),
            "features": json.dumps(demo_features, ensure_ascii=False),
        }
        existing_project = db.get(Project, demo_project_data["id"])
        if existing_project:
            for key, val in demo_project_data.items():
                setattr(existing_project, key, val)
        else:
            db.add(Project(**demo_project_data))

        db.commit()
        return question_count, 1
    finally:
        db.close()


if __name__ == "__main__":
    q_count, p_count = import_seed_data()
    print(f"Imported {q_count} questions and {p_count} demo project into studioquest.db.")
