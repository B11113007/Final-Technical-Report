import sys
import uuid
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from database import SessionLocal
from main import app
from models import Classroom, ClassroomMember, Project, SavedQuestion, User, UserQuestionHistory, UserSession


def test_zero_localstorage_in_frontend():
    html = open("frontend/index.html", encoding="utf-8").read()
    assert "localStorage" not in html, "frontend/index.html must not contain any localStorage reference!"
    assert "studioquest_tab_token" in html, "frontend/index.html should isolate sessions per tab!"


def test_demo_accounts_and_auth_guards():
    anon_client = TestClient(app)
    assert anon_client.get("/api/auth/me").status_code == 401
    assert anon_client.get("/api/classrooms").status_code == 401
    assert anon_client.post("/api/classrooms", json={"name": "Hack Class"}).status_code == 401

    # Demo Student logs in with HttpOnly cookie
    stu_client = TestClient(app)
    res = stu_client.post(
        "/api/auth/login",
        json={"username": "student@studioquest.edu", "password": "demo1234"},
    )
    assert res.status_code == 200, res.text
    me_data = res.json()
    assert me_data["user"]["role"] == "student"
    assert me_data["user"]["streak_count"] >= 1
    assert me_data["active_project"] is not None

    # Student MUST be blocked (403) from teacher-only endpoints
    assert stu_client.post("/api/classrooms", json={"name": "Fake Class"}).status_code == 403
    cls_res = stu_client.get("/api/classrooms")
    assert cls_res.status_code == 200
    assert any(c["join_code"] == "ARCH26" for c in cls_res.json()["classrooms"])
    arch26_id = next(c["id"] for c in cls_res.json()["classrooms"] if c["join_code"] == "ARCH26")

    assert stu_client.get(f"/api/classrooms/{arch26_id}/analytics").status_code == 403
    lb_res = stu_client.get(f"/api/classrooms/{arch26_id}/leaderboard")
    assert lb_res.status_code == 200
    assert len(lb_res.json()["leaderboard"]) >= 4

    # Demo Teacher logs in and views real Mistake Analytics
    t_client = TestClient(app)
    t_login = t_client.post(
        "/api/auth/login",
        json={"username": "teacher@studioquest.edu", "password": "demo1234"},
    )
    assert t_login.status_code == 200, t_login.text
    assert t_login.json()["user"]["role"] == "teacher"

    an_res = t_client.get(f"/api/classrooms/{arch26_id}/analytics")
    assert an_res.status_code == 200, an_res.text
    analytics = an_res.json()
    assert analytics["summary"]["student_count"] >= 4
    assert len(analytics["top_missed_questions"]) >= 1
    assert len(analytics["subject_breakdown"]) >= 1


def test_register_server_grading_bookmark_and_classroom_flow():
    suffix = uuid.uuid4().hex[:6]
    teacher_user = f"prof_{suffix}@test.edu"
    student_user = f"stu_{suffix}@test.edu"

    t_client = TestClient(app)
    s_client = TestClient(app)

    # 1. Register Teacher & Create Classroom
    r_t = t_client.post(
        "/api/auth/register",
        json={
            "username": teacher_user,
            "password": "pass1234",
            "display_name": "Prof. Tester",
            "role": "teacher",
        },
    )
    assert r_t.status_code == 200, r_t.text
    t_id = r_t.json()["user"]["id"]

    c_res = t_client.post(
        "/api/classrooms",
        json={"name": f"Test Studio {suffix}", "description": "Automated Verification Cohort"},
    )
    assert c_res.status_code == 200, c_res.text
    classroom = c_res.json()
    join_code = classroom["join_code"]
    assert len(join_code) == 6

    # 2. Register Student & Join Classroom
    r_s = s_client.post(
        "/api/auth/register",
        json={
            "username": student_user,
            "password": "pass1234",
            "display_name": "Student Tester",
            "role": "student",
        },
    )
    assert r_s.status_code == 200, r_s.text
    s_id = r_s.json()["user"]["id"]
    proj_id = r_s.json()["active_project"]["id"]

    j_res = s_client.post("/api/classrooms/join", json={"join_code": join_code.lower()})
    assert j_res.status_code == 200, j_res.text
    assert j_res.json()["classroom"]["id"] == classroom["id"]

    # 3. Assemble quest, forge client is_correct=True on a WRONG answer, verify server catches it!
    q_res = s_client.post("/api/quest/assemble", json={"project_id": proj_id, "week": 2})
    assert q_res.status_code == 200, q_res.text
    qs = q_res.json()["questions"]
    assert len(qs) == 5

    right_idx = qs[0]["correct_index"]
    wrong_idx = (qs[1]["correct_index"] + 1) % 4

    sub_res = s_client.post(
        "/api/quest/submit",
        json={
            "quest_id": q_res.json()["quest_id"],
            "project_id": proj_id,
            "results": [
                {"question_id": qs[0]["id"], "selected_index": right_idx, "is_correct": False},
                {"question_id": qs[1]["id"], "selected_index": wrong_idx, "is_correct": True},
            ],
        },
    )
    assert sub_res.status_code == 200, sub_res.text
    sub_data = sub_res.json()
    assert sub_data["correct_count"] == 1, f"Server should grade strictly by selected_index, got {sub_data}"
    assert sub_data["xp_earned"] == 20
    assert sub_data["total_xp"] == 20
    assert sub_data["streak_count"] == 1
    assert sub_data["streak_incremented"] is True

    # Submitting a second set same day gives XP without incrementing streak > 1
    sub_res2 = s_client.post(
        "/api/quest/submit",
        json={
            "quest_id": q_res.json()["quest_id"],
            "project_id": proj_id,
            "results": [{"question_id": qs[2]["id"], "selected_index": qs[2]["correct_index"]}],
        },
    )
    assert sub_res2.status_code == 200
    assert sub_res2.json()["total_xp"] == 40
    assert sub_res2.json()["streak_count"] == 1
    assert sub_res2.json()["streak_incremented"] is False

    # 4. Cloud Saved Question Bookmark
    assert s_client.post(f"/api/saved-questions/{qs[1]['id']}").status_code == 200
    saved_list = s_client.get("/api/saved-questions").json()["items"]
    assert len(saved_list) == 1 and saved_list[0]["id"] == qs[1]["id"]

    # 5. Live Leaderboard & Teacher Mistake Analytics reflect the real wrong answer!
    lb = s_client.get(f"/api/classrooms/{classroom['id']}/leaderboard").json()["leaderboard"]
    assert len(lb) == 1 and lb[0]["xp"] == 40 and lb[0]["streak_count"] == 1

    an = t_client.get(f"/api/classrooms/{classroom['id']}/analytics").json()
    assert an["summary"]["student_count"] == 1
    assert any(m["question_id"] == qs[1]["id"] for m in an["top_missed_questions"])

    # Cleanup synthetic test records from studioquest.db
    db = SessionLocal()
    try:
        db.query(UserQuestionHistory).filter(UserQuestionHistory.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(SavedQuestion).filter(SavedQuestion.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(ClassroomMember).filter(ClassroomMember.classroom_id == classroom["id"]).delete(synchronize_session=False)
        db.query(Classroom).filter(Classroom.id == classroom["id"]).delete(synchronize_session=False)
        db.query(UserSession).filter(UserSession.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(Project).filter(Project.owner_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_per_tab_isolated_bearer_sessions():
    """Simulate two ordinary tabs inside the same Chrome browser using Bearer mode."""
    shared_browser = TestClient(app)

    t_login = shared_browser.post(
        "/api/auth/login",
        headers={"X-Auth-Mode": "bearer"},
        json={"username": "teacher@studioquest.edu", "password": "demo1234"},
    )
    assert t_login.status_code == 200
    assert "set-cookie" not in {k.lower() for k in t_login.headers.keys()}
    teacher_token = t_login.json()["session_token"]

    s_login = shared_browser.post(
        "/api/auth/login",
        headers={"X-Auth-Mode": "bearer"},
        json={"username": "student@studioquest.edu", "password": "demo1234"},
    )
    assert s_login.status_code == 200
    assert "set-cookie" not in {k.lower() for k in s_login.headers.keys()}
    student_token = s_login.json()["session_token"]

    # Tab 1 remains Teacher; Tab 2 remains Student
    me_t = shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {teacher_token}"})
    me_s = shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {student_token}"})
    assert me_t.status_code == 200 and me_t.json()["user"]["role"] == "teacher"
    assert me_s.status_code == 200 and me_s.json()["user"]["role"] == "student"

    # Teacher tab retains analytics access; Student tab gets 403
    assert shared_browser.get(
        "/api/classrooms/cls_arch26/analytics",
        headers={"Authorization": f"Bearer {teacher_token}"},
    ).status_code == 200
    assert shared_browser.get(
        "/api/classrooms/cls_arch26/analytics",
        headers={"Authorization": f"Bearer {student_token}"},
    ).status_code == 403

    # Logging out Student tab does NOT affect Teacher tab
    assert shared_browser.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {student_token}"},
    ).status_code == 200
    assert shared_browser.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {student_token}"},
    ).status_code == 401
    assert shared_browser.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {teacher_token}"},
    ).status_code == 200


if __name__ == "__main__":
    test_zero_localstorage_in_frontend()
    test_demo_accounts_and_auth_guards()
    test_per_tab_isolated_bearer_sessions()
    test_register_server_grading_bookmark_and_classroom_flow()
    print("ALL AUTH, ZERO-LOCALSTORAGE, PER-TAB BEARER, SERVER-GRADING & CLASSROOM TESTS PASSED!")
