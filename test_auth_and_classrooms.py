from datetime import date, timedelta
import sys
import uuid
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from auth import get_taipei_today_str
from database import SessionLocal
from main import app
from models import (
    Classroom,
    ClassroomDailyQuest,
    ClassroomMember,
    ClassroomSubmission,
    Project,
    SavedQuestion,
    User,
    UserQuestionHistory,
    UserSession,
)


def test_frontend_clean_and_zero_localstorage():
    html = open("frontend/index.html", encoding="utf-8").read()
    assert "localStorage" not in html, "frontend/index.html must not contain any localStorage reference!"
    assert "studioquest_tab_token" in html, "frontend/index.html must use per-tab Bearer sessionStorage!"
    for deleted_label in (
        "Cohort Accuracy",
        "Weakest Exam Subject",
        "Curated Live Bank",
        "Error Rate by Design Phase",
        "published Set #",
        "Published fresh Set #",
        "Extra Class Practice Project Switcher",
    ):
        assert deleted_label not in html, f"Deleted label still present in UI: {deleted_label}"
    for required_label in (
        "Published successfully!",
        "Extra Class Practice",
        "Target Classroom",
        "All Folders",
        "Student Guide",
        "Teacher Guide",
    ):
        assert required_label in html, f"Required UI label missing: {required_label}"


def test_demo_accounts_and_auth_guards():
    anon_client = TestClient(app)
    assert anon_client.get("/api/auth/me").status_code == 401
    assert anon_client.get("/api/classrooms").status_code == 401
    assert anon_client.post("/api/classrooms", json={"name": "Hack Class"}).status_code == 401

    stu_client = TestClient(app)
    res = stu_client.post(
        "/api/auth/login",
        json={"username": "student@studioquest.edu", "password": "demo1234"},
    )
    assert res.status_code == 200, res.text
    me_data = res.json()
    assert me_data["user"]["role"] == "student"

    # Student MUST be blocked (403) from teacher-only endpoints
    assert stu_client.post("/api/classrooms", json={"name": "Fake Class"}).status_code == 403
    assert stu_client.get("/api/classrooms/cls_arch26/analytics").status_code == 403
    assert stu_client.post("/api/classrooms/cls_arch26/daily-quest/publish").status_code == 403

    lb_res = stu_client.get("/api/classrooms/cls_arch26/leaderboard")
    assert lb_res.status_code == 200
    assert len(lb_res.json()["leaderboard"]) >= 4

    t_client = TestClient(app)
    t_login = t_client.post(
        "/api/auth/login",
        json={"username": "teacher@studioquest.edu", "password": "demo1234"},
    )
    assert t_login.status_code == 200
    an_res = t_client.get("/api/classrooms/cls_arch26/analytics")
    assert an_res.status_code == 200
    an = an_res.json()
    assert "cohort_accuracy" not in an["summary"]
    assert "top_weak_subject" not in an["summary"]
    assert "phase_breakdown" not in an
    assert len(an["recent_submissions"]) >= 3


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

    me_t = shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {teacher_token}"})
    me_s = shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {student_token}"})
    assert me_t.status_code == 200 and me_t.json()["user"]["role"] == "teacher"
    assert me_s.status_code == 200 and me_s.json()["user"]["role"] == "student"

    assert shared_browser.get(
        "/api/classrooms/cls_arch26/analytics",
        headers={"Authorization": f"Bearer {teacher_token}"},
    ).status_code == 200
    assert shared_browser.get(
        "/api/classrooms/cls_arch26/analytics",
        headers={"Authorization": f"Bearer {student_token}"},
    ).status_code == 403

    assert shared_browser.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {student_token}"},
    ).status_code == 200
    assert shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {student_token}"}).status_code == 401
    assert shared_browser.get("/api/auth/me", headers={"Authorization": f"Bearer {teacher_token}"}).status_code == 200


def test_classroom_isolation_uniform_quest_and_analytics():
    suffix = uuid.uuid4().hex[:6]
    t_client = TestClient(app)
    s1_client = TestClient(app)
    s2_client = TestClient(app)

    # 1. Teacher registers & creates classroom with custom Studio Project
    rt = t_client.post(
        "/api/auth/register",
        json={"username": f"prof_{suffix}@test.edu", "password": "pass1234", "display_name": "Prof. Test", "role": "teacher"},
    )
    assert rt.status_code == 200
    t_id = rt.json()["user"]["id"]

    c_res = t_client.post(
        "/api/classrooms",
        json={
            "name": f"Timber Studio {suffix}",
            "project_title": "Museum Timber Roof",
            "typology_primary": "D2",
            "structural_material": "Wood",
            "total_weeks": 8,
            "current_week": 3,
        },
    )
    assert c_res.status_code == 200, c_res.text
    classroom = c_res.json()
    cls_id = classroom["id"]
    join_code = classroom["join_code"]
    assert classroom["project"]["typology_primary"] == "D2"
    assert classroom["project"]["structural_material"] == "Wood"
    assert classroom["project"]["phase"] == "S2_Grid"

    # 2. Register 2 students and join the classroom
    r1 = s1_client.post(
        "/api/auth/register",
        json={"username": f"s1_{suffix}@test.edu", "password": "pass1234", "display_name": "Student One", "role": "student"},
    )
    r2 = s2_client.post(
        "/api/auth/register",
        json={"username": f"s2_{suffix}@test.edu", "password": "pass1234", "display_name": "Student Two", "role": "student"},
    )
    s1_id = r1.json()["user"]["id"]
    s1_proj = r1.json()["active_project"]["id"]
    s2_id = r2.json()["user"]["id"]

    assert s1_client.post("/api/classrooms/join", json={"join_code": join_code}).status_code == 200
    assert s2_client.post("/api/classrooms/join", json={"join_code": join_code}).status_code == 200

    # 3. Verify both students receive the EXACT SAME 5 uniform classroom questions
    dq1 = s1_client.get(f"/api/classrooms/{cls_id}/daily-quest").json()
    dq2 = s2_client.get(f"/api/classrooms/{cls_id}/daily-quest").json()
    qids1 = [q["id"] for q in dq1["questions"]]
    qids2 = [q["id"] for q in dq2["questions"]]
    assert len(qids1) == 5
    assert qids1 == qids2, "All students in the same classroom must get the exact same 5 daily questions!"
    assert dq1["already_submitted"] is False

    # 4. Student 1 does unlimited PERSONAL practice & PERSONAL bookmark -> verify ZERO leak into classroom
    pq = s1_client.post("/api/quest/assemble", json={"project_id": s1_proj, "week": 1}).json()["questions"]
    p_sub = s1_client.post(
        "/api/quest/submit",
        json={
            "quest_id": "personal_1",
            "project_id": s1_proj,
            "results": [{"question_id": q["id"], "selected_index": q["correct_index"]} for q in pq],
        },
    ).json()
    assert p_sub["total_xp"] == 100
    assert p_sub["streak_count"] == 1
    assert s1_client.post(f"/api/saved-questions/{pq[0]['id']}").status_code == 200

    # Classroom streak, XP, saved questions, and teacher analytics must still be ZERO!
    lb_before = s1_client.get(f"/api/classrooms/{cls_id}/leaderboard").json()["leaderboard"]
    s1_lb = next(r for r in lb_before if r["user_id"] == s1_id)
    assert s1_lb["xp"] == 0 and s1_lb["streak_count"] == 0
    assert len(s1_client.get(f"/api/saved-questions?classroom_id={cls_id}").json()["items"]) == 0
    an_before = t_client.get(f"/api/classrooms/{cls_id}/analytics").json()
    assert an_before["summary"]["completed_today_count"] == 0
    assert len(an_before["recent_submissions"]) == 0

    # 5. Student 1 submits Classroom Set #1 (Q0 deliberately WRONG, Q1..Q4 RIGHT) + Classroom bookmark
    cls_qs = dq1["questions"]
    wrong_q0_idx = (cls_qs[0]["correct_index"] + 1) % 4
    cls_answers = [{"question_id": cls_qs[0]["id"], "selected_index": wrong_q0_idx}] + [
        {"question_id": q["id"], "selected_index": q["correct_index"]} for q in cls_qs[1:]
    ]
    c_sub = s1_client.post(
        f"/api/classrooms/{cls_id}/daily-quest/submit",
        json={"daily_quest_id": dq1["daily_quest_id"], "results": cls_answers},
    )
    assert c_sub.status_code == 200, c_sub.text
    c_data = c_sub.json()
    assert c_data["score"] == 4
    assert c_data["xp_earned"] == 80
    assert c_data["classroom_xp"] == 80
    assert c_data["classroom_streak"] == 1

    # Personal XP stays 100 while cumulative account total_xp sums Personal + Classroom (180)!
    assert c_data["account_total_xp"] == 180
    me_after_cls = s1_client.get("/api/auth/me").json()
    assert me_after_cls["user"]["xp"] == 100
    assert me_after_cls["user"]["total_xp"] == 180

    # Classroom bookmark stays isolated from Personal bookmarks, and folders API groups them cleanly
    assert s1_client.post(f"/api/saved-questions/{cls_qs[0]['id']}?classroom_id={cls_id}").status_code == 200
    assert len(s1_client.get("/api/saved-questions").json()["items"]) == 1
    assert len(s1_client.get(f"/api/saved-questions?classroom_id={cls_id}").json()["items"]) == 1
    folders_res = s1_client.get("/api/saved-questions/folders")
    assert folders_res.status_code == 200
    folders_data = folders_res.json()
    assert folders_data["total_count"] == 2
    assert any(f["kind"] == "classroom" and len(f["items"]) == 1 for f in folders_data["folders"])

    # Duplicate submission same set/day MUST be blocked (409)
    dup_res = s1_client.post(
        f"/api/classrooms/{cls_id}/daily-quest/submit",
        json={"daily_quest_id": dq1["daily_quest_id"], "results": cls_answers},
    )
    assert dup_res.status_code == 409

    # 6. Teacher Analytics shows exact 4 KPIs, today's A/B/C/D option counts, & per-submission detail
    an_after = t_client.get(f"/api/classrooms/{cls_id}/analytics").json()
    assert an_after["summary"]["student_count"] == 2
    assert an_after["summary"]["completed_today_count"] == 1
    assert an_after["summary"]["completion_rate"] == 50.0
    assert an_after["summary"]["at_risk_count"] == 1
    assert an_after["summary"]["top_bookmarked"]["question_id"] == cls_qs[0]["id"]
    assert an_after["today_quest"]["questions"][0]["wrong_count"] == 1
    wrong_letter = ["A", "B", "C", "D"][wrong_q0_idx]
    assert an_after["today_quest"]["questions"][0]["option_counts"][wrong_letter] == 1
    assert len(an_after["recent_submissions"]) == 1
    assert an_after["recent_submissions"][0]["details"][0]["selected_letter"] == wrong_letter
    assert an_after["recent_submissions"][0]["details"][0]["is_correct"] is False

    # 7. Teacher publishes fresh Set #2 -> students get a new 5-Q set
    pub = t_client.post(f"/api/classrooms/{cls_id}/daily-quest/publish")
    assert pub.status_code == 200
    assert pub.json()["set_number"] == 2
    dq_set2 = s1_client.get(f"/api/classrooms/{cls_id}/daily-quest").json()
    assert dq_set2["set_number"] == 2
    assert dq_set2["already_submitted"] is False
    assert [q["id"] for q in dq_set2["questions"]] != qids1

    # Cleanup synthetic records cleanly
    db = SessionLocal()
    try:
        db.query(ClassroomSubmission).filter(ClassroomSubmission.classroom_id == cls_id).delete(synchronize_session=False)
        db.query(ClassroomDailyQuest).filter(ClassroomDailyQuest.classroom_id == cls_id).delete(synchronize_session=False)
        db.query(UserQuestionHistory).filter(UserQuestionHistory.user_id.in_([t_id, s1_id, s2_id])).delete(synchronize_session=False)
        db.query(SavedQuestion).filter(SavedQuestion.user_id.in_([t_id, s1_id, s2_id])).delete(synchronize_session=False)
        db.query(ClassroomMember).filter(ClassroomMember.classroom_id == cls_id).delete(synchronize_session=False)
        db.query(Classroom).filter(Classroom.id == cls_id).delete(synchronize_session=False)
        db.query(UserSession).filter(UserSession.user_id.in_([t_id, s1_id, s2_id])).delete(synchronize_session=False)
        db.query(Project).filter(Project.id == classroom["project"]["id"]).delete(synchronize_session=False)
        db.query(Project).filter(Project.owner_id.in_([t_id, s1_id, s2_id])).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([t_id, s1_id, s2_id])).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_delete_classroom_and_multiple_extra_practice_projects():
    suffix = uuid.uuid4().hex[:6]
    t_client = TestClient(app)
    s_client = TestClient(app)

    rt = t_client.post(
        "/api/auth/register",
        json={"username": f"tdel_{suffix}@test.edu", "password": "pass1234", "display_name": "Prof Del", "role": "teacher"},
    )
    assert rt.status_code == 200
    t_id = rt.json()["user"]["id"]

    rs = s_client.post(
        "/api/auth/register",
        json={"username": f"sproj_{suffix}@test.edu", "password": "pass1234", "display_name": "Stu Multi", "role": "student"},
    )
    assert rs.status_code == 200
    s_id = rs.json()["user"]["id"]
    proj1_id = rs.json()["active_project"]["id"]

    # Teacher creates classroom -> student cannot delete (403) -> teacher deletes (200) -> 404 after
    c_res = t_client.post(
        "/api/classrooms",
        json={"name": f"Temp Studio {suffix}", "typology_primary": "H2", "structural_material": "RC"},
    )
    assert c_res.status_code == 200
    cls_id = c_res.json()["id"]
    cls_proj_id = c_res.json()["project"]["id"]
    assert s_client.post("/api/classrooms/join", json={"join_code": c_res.json()["join_code"]}).status_code == 200

    assert s_client.delete(f"/api/classrooms/{cls_id}").status_code == 403
    del_cls = t_client.delete(f"/api/classrooms/{cls_id}")
    assert del_cls.status_code == 200 and del_cls.json()["status"] == "deleted"
    assert t_client.get(f"/api/classrooms/{cls_id}/analytics").status_code == 404
    assert all(c["id"] != cls_id for c in s_client.get("/api/classrooms").json()["classrooms"])

    # Student creates custom Extra Class Practice project #2 (create_new=True)
    p2_res = s_client.post(
        "/api/projects",
        json={
            "create_new": True,
            "title": "Seismic Steel Prep",
            "typology_primary": "B4",
            "structural_material": "Steel",
            "total_weeks": 8,
            "current_week": 2,
        },
    )
    assert p2_res.status_code == 200, p2_res.text
    proj2_id = p2_res.json()["id"]
    assert proj2_id != proj1_id
    assert p2_res.json()["day_in_week"] == 1
    assert p2_res.json()["project_streak"] == 0

    # Set proj1 start_date = 3 days ago -> independent Day 4 vs proj2 Day 1
    today_dt = date.fromisoformat(get_taipei_today_str())
    db = SessionLocal()
    try:
        p1_row = db.get(Project, proj1_id)
        p1_row.start_date = (today_dt - timedelta(days=3)).isoformat()
        db.commit()
    finally:
        db.close()

    proj_list = s_client.get("/api/projects").json()["projects"]
    p1_data = next(p for p in proj_list if p["id"] == proj1_id)
    p2_data = next(p for p in proj_list if p["id"] == proj2_id)
    assert p1_data["day_in_week"] == 4
    assert p2_data["day_in_week"] == 1

    # Renaming proj1 preserves start_date -> still Day 4
    ren_res = s_client.patch(f"/api/projects/{proj1_id}", json={"title": "Renamed Waterfront Pavilion"})
    assert ren_res.status_code == 200
    assert ren_res.json()["title"] == "Renamed Waterfront Pavilion"
    assert ren_res.json()["day_in_week"] == 4

    # Completing quest & bookmarking on proj1 leaves proj2 XP, streak, and bookmarks isolated at 0
    pq1 = s_client.post("/api/quest/assemble", json={"project_id": proj1_id, "week": 1}).json()["questions"]
    sub1 = s_client.post(
        "/api/quest/submit",
        json={
            "quest_id": f"q_{proj1_id}",
            "project_id": proj1_id,
            "results": [{"question_id": q["id"], "selected_index": q["correct_index"]} for q in pq1],
        },
    ).json()
    assert sub1["project_xp"] == 100
    assert sub1["project_streak"] == 1
    assert s_client.post(f"/api/saved-questions/{pq1[0]['id']}?project_id={proj1_id}").status_code == 200

    proj_list_after = s_client.get("/api/projects").json()["projects"]
    p1_after = next(p for p in proj_list_after if p["id"] == proj1_id)
    p2_after = next(p for p in proj_list_after if p["id"] == proj2_id)
    assert p1_after["project_xp"] == 100 and p1_after["project_streak"] == 1
    assert p2_after["project_xp"] == 0 and p2_after["project_streak"] == 0
    assert len(s_client.get(f"/api/saved-questions?project_id={proj1_id}").json()["items"]) == 1
    assert len(s_client.get(f"/api/saved-questions?project_id={proj2_id}").json()["items"]) == 0
    assert sub1["account_total_xp"] >= 100

    folders_multi = s_client.get("/api/saved-questions/folders").json()
    p1_folder = next(f for f in folders_multi["folders"] if f["project_id"] == proj1_id)
    p2_folder = next(f for f in folders_multi["folders"] if f["project_id"] == proj2_id)
    assert len(p1_folder["items"]) == 1 and len(p2_folder["items"]) == 0

    # Switch active project & delete proj2
    assert s_client.post(f"/api/projects/{proj1_id}/activate").status_code == 200
    assert s_client.delete(f"/api/projects/{proj2_id}").status_code == 200
    assert all(p["id"] != proj2_id for p in s_client.get("/api/projects").json()["projects"])

    # Cleanup remaining synthetic user records
    db = SessionLocal()
    try:
        db.query(UserQuestionHistory).filter(UserQuestionHistory.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(SavedQuestion).filter(SavedQuestion.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(UserSession).filter(UserSession.user_id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.query(Project).filter(Project.id.in_([proj1_id, proj2_id, cls_proj_id])).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_([t_id, s_id])).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    test_frontend_clean_and_zero_localstorage()
    test_demo_accounts_and_auth_guards()
    test_per_tab_isolated_bearer_sessions()
    test_classroom_isolation_uniform_quest_and_analytics()
    test_delete_classroom_and_multiple_extra_practice_projects()
    print("ALL CLASSROOM ISOLATION, UNIFORM DAILY QUEST & SUBMISSION ANALYTICS TESTS PASSED!")
