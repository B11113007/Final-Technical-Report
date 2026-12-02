import json
import sys
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from database import SessionLocal
from main import app
from models import Project, Question, UserQuestionHistory

client = TestClient(app)


def test_650_exam_bank_integrity():
    db = SessionLocal()
    try:
        total = db.query(Question).count()
        assert total == 650, f"Expected 650 questions, got {total}"
        for q in db.query(Question).all():
            assert q.answer in {"A", "B", "C", "D"}, f"{q.id} bad answer: {q.answer}"
            opts = json.loads(q.options)
            assert set(opts.keys()) == {"A", "B", "C", "D"}, f"{q.id} missing options"
            assert all(bool(str(v).strip()) for v in opts.values()), f"{q.id} empty option"
            phases = json.loads(q.phases)
            assert len(phases) >= 1, f"{q.id} empty phases"
    finally:
        db.close()


def test_all_phases_and_schedules():
    # 8-week schedule covering S1..S4
    expected_8w = {
        1: "S1_Site",
        2: "S1_Site",
        3: "S2_Grid",
        4: "S2_Grid",
        5: "S3_Plan",
        6: "S3_Plan",
        7: "S4_Detail",
        8: "S4_Detail",
    }
    for wk, exp_phase in expected_8w.items():
        res = client.post(
            "/api/quest/assemble",
            json={"project_id": "ntust_coliving_01", "week": wk, "user_id": "test_user_650"},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["phase"] == exp_phase, f"W{wk} got {data['phase']}"
        assert data["total_questions"] == 5
        assert len(data["questions"]) == 5
        ids = [q["id"] for q in data["questions"]]
        assert len(set(ids)) == 5
        for q in data["questions"]:
            assert q["answer"] in {"A", "B", "C", "D"}
            assert len(q["options_list"]) == 4
            assert 0 <= q["correct_index"] <= 3


def test_submit_persistence_and_reset():
    # Create temporary project with Wood material and D4 school typology
    create_res = client.post(
        "/api/projects",
        json={
            "id": "test_proj_650",
            "title": "650題庫驗證測試專案",
            "typology_primary": "D4",
            "structural_material": "Wood",
            "total_weeks": 16,
            "current_week": 6,
            "features": {"has_atrium": True},
        },
    )
    assert create_res.status_code == 200, create_res.text
    assert create_res.json()["phase"] == "S2_Grid"

    assemble_res = client.post(
        "/api/quest/assemble",
        json={"project_id": "test_proj_650", "user_id": "hist_tester_01"},
    )
    assert assemble_res.status_code == 200, assemble_res.text
    q_list = assemble_res.json()["questions"]
    assert len(q_list) == 5

    submit_res = client.post(
        "/api/quest/submit",
        json={
            "quest_id": assemble_res.json()["quest_id"],
            "user_id": "hist_tester_01",
            "project_id": "test_proj_650",
            "results": [
                {"question_id": q_list[0]["id"], "is_correct": True, "is_relevant": True},
                {"question_id": q_list[1]["id"], "is_correct": False, "is_relevant": False},
            ],
        },
    )
    assert submit_res.status_code == 200, submit_res.text
    assert submit_res.json()["xp_earned"] == 20

    db = SessionLocal()
    try:
        rows = (
            db.query(UserQuestionHistory)
            .filter_by(user_id="hist_tester_01", project_id="test_proj_650")
            .all()
        )
        assert len(rows) == 2
        row_map = {r.question_id: r for r in rows}
        assert row_map[q_list[0]["id"]].correct_count == 1
        assert row_map[q_list[0]["id"]].cycle_seen == 1
        assert row_map[q_list[0]["id"]].is_relevant == 1
        assert row_map[q_list[1]["id"]].wrong_count == 1
    finally:
        db.close()

    reset_res = client.post(
        "/api/projects/test_proj_650/reset-history",
        json={"user_id": "hist_tester_01"},
    )
    assert reset_res.status_code == 200, reset_res.text
    assert reset_res.json()["reset_rows"] == 2

    db = SessionLocal()
    try:
        for r in db.query(UserQuestionHistory).filter_by(project_id="test_proj_650").all():
            assert r.cycle_seen == 0
        db.query(UserQuestionHistory).filter_by(project_id="test_proj_650").delete()
        proj = db.get(Project, "test_proj_650")
        if proj:
            db.delete(proj)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    test_650_exam_bank_integrity()
    test_all_phases_and_schedules()
    test_submit_persistence_and_reset()
    print("ALL 650 EXAM BANK & ENGINE V2 TESTS PASSED!")
