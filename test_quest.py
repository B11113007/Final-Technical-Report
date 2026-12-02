import json
import sys
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from database import SessionLocal
from import_seed import import_seed_data
from main import app
from models import Project, Question

client = TestClient(app)


def test_seed_data_counts():
    db = SessionLocal()
    try:
        total_questions = db.query(Question).count()
        active_questions = db.query(Question).filter(Question.is_active == 1).count()
        bonus_questions = db.query(Question).filter(Question.is_active == 0).count()
        project = db.get(Project, "ntust_coliving_01")

        assert total_questions == 32, f"Expected 32 questions, got {total_questions}"
        assert active_questions == 24, f"Expected 24 active questions, got {active_questions}"
        assert bonus_questions == 8, f"Expected 8 bonus questions, got {bonus_questions}"
        assert project is not None, "Demo project ntust_coliving_01 not found"
        assert project.title == "中山青年共享公寓設計"
        assert project.current_week == 4
    finally:
        db.close()


def _validate_question_item(item: dict):
    assert item["id"]
    assert item["stem"]
    assert set(item["options"].keys()) == {"A", "B", "C", "D"}
    assert all(bool(v.strip()) for v in item["options"].values())
    assert item["answer"] in {"A", "B", "C", "D"}
    assert item["law_code_ref"]
    assert item["design_tip"]


def test_week4_quest_assemble():
    response = client.post(
        "/api/quest/assemble",
        json={"project_id": "ntust_coliving_01", "week": 4},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("access-control-allow-origin") in {
        "*",
        "http://localhost:5173",
    }

    data = response.json()
    assert data["status"] == "success"
    assert data["project_id"] == "ntust_coliving_01"
    assert data["week"] == 4
    assert data["phase"] == "S2_Grid"
    assert data["total_questions"] == 5
    assert len(data["questions"]) == 5

    expected_roles = [
        "Slot_1_Law_Focus",
        "Slot_2_Construction_Focus",
        "Slot_3_Structure_Intuition",
        "Slot_4_MEP_Context",
        "Slot_5_Practical_Trivia",
    ]
    actual_roles = [q["quest_role"] for q in data["questions"]]
    assert actual_roles == expected_roles, f"Unexpected roles: {actual_roles}"

    ids = [q["id"] for q in data["questions"]]
    assert len(set(ids)) == 5, "Duplicate question IDs in 5-slot quest"

    for q in data["questions"]:
        _validate_question_item(q)

    bonus = data["bonus_question"]
    assert bonus is not None, "Expected 1 bonus question"
    assert bonus["quest_role"] == "Bonus_Prior_Review"
    assert bonus["id"] not in ids
    _validate_question_item(bonus)

    print("Week 4 Quest Assemble Response Summary:")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def test_all_weeks_1_to_8():
    for week in range(1, 9):
        response = client.post(
            "/api/quest/assemble",
            json={"project_id": "ntust_coliving_01", "week": week},
        )
        assert response.status_code == 200, f"Week {week} failed: {response.text}"
        data = response.json()
        assert len(data["questions"]) == 5, f"Week {week} returned {len(data['questions'])} questions"
        assert data["bonus_question"] is not None, f"Week {week} missing bonus question"


def test_frontend_contract_endpoints():
    # 1. Syllabus parse
    parse_res = client.post("/api/syllabus/parse")
    assert parse_res.status_code == 200, parse_res.text
    parsed = parse_res.json()
    assert parsed["project_id"] == "ntust_coliving_01"
    assert isinstance(parsed["feature_flags"], list)

    # 2. Frontend-style assemble payload + compatibility fields
    assemble_res = client.post(
        "/api/quest/assemble",
        json={
            "user_id": "student_m11513002",
            "typology": "H-2",
            "phase": "P2_Core",
            "current_week": 4,
            "feature_flags": ["has_atrium", "has_basement_parking"],
        },
    )
    assert assemble_res.status_code == 200, assemble_res.text
    q0 = assemble_res.json()["questions"][0]
    assert isinstance(q0["options_list"], list) and len(q0["options_list"]) == 4
    assert 0 <= q0["correct_index"] <= 3
    assert q0["law_reference"]
    assert q0["design_tip_error"] and q0["design_tip_correct"]

    # 3. Quest submit
    submit_res = client.post(
        "/api/quest/submit",
        json={
            "quest_id": assemble_res.json()["quest_id"],
            "results": [{"question_id": q0["id"], "is_correct": True, "is_relevant": False}],
        },
    )
    assert submit_res.status_code == 200, submit_res.text
    assert submit_res.json()["xp_earned"] == 20


if __name__ == "__main__":
    import_seed_data()
    test_seed_data_counts()
    test_week4_quest_assemble()
    test_all_weeks_1_to_8()
    test_frontend_contract_endpoints()
    print("\nALL VERIFICATION CHECKS PASSED!")
