# StudioQuest Frontend Redesign Handoff & Logic Guardrails Guide

> **For Frontend Engineers & UI Designers**: This document explains the architecture behind `frontend/index.html`, the 5 critical system rules you must NOT break while restyling, and a line-by-line map showing which sections are safe to redesign freely versus which sections protect core logic. The app also includes a built-in **`📖 Tutorial`** modal (accessible from both the Sign-In screen and top-right header) with bilingual **Student Guide / Teacher Guide** walkthroughs.

---

## 1. File Overview

| File | Role | Needs Edit During UI Redesign? |
| :--- | :--- | :--- |
| [frontend/index.html](../frontend/index.html) | Single-file React 18 + Babel + Tailwind CSS SPA (entire UI lives here) | **Yes (Primary Target)** |
| [main.py](../main.py) | FastAPI backend API & static entry point (`/` and `/app` serve `frontend/index.html`) | No (API only) |
| [docs/FRONTEND_UI_LOGIC_MAP.html](./FRONTEND_UI_LOGIC_MAP.html) | **Visual 16:9 UI & Logic Guardrails Map (open in browser for quick reference)** | Reference only |
| [test_auth_and_classrooms.py](../test_auth_and_classrooms.py) | Automated regression suite checking UI guardrails & all API contracts | Run after redesign |

---

## 2. 🚨 Five Non-Negotiable Logic Guardrails (DO NOT BREAK)

1. **Rule 1: Zero Browser `localStorage` Anywhere in `frontend/index.html` (Including Comments)**
   - Authentication state uses **per-tab `sessionStorage`** under key **`studioquest_tab_token`** (`TAB_SESSION_KEY`) plus `apiFetch()` injecting `Authorization: Bearer <token>`. This lets presenters run a Teacher tab and a Student tab side-by-side in the same browser without overwriting each other.
   - **Automated check**: `test_frontend_clean_and_zero_localstorage()` fails if the substring `localStorage` appears anywhere in `frontend/index.html` — do not even mention it in code comments!

2. **Rule 2: Never Compute or Override Scores, XP, Streaks, or Day Counters Client-Side**
   - Every authoritative metric is calculated on the FastAPI server and persisted in Cloud DB (PostgreSQL on Render / SQLite locally):
     - **Header Account Total XP (`accountTotalXp`)**: Driven by `user.total_xp` from `/api/auth/me` and `submitData.account_total_xp` after submissions (cumulative XP across ALL Classrooms + ALL Extra Class Practice projects).
     - **Extra Class Practice Cards**: Each card displays ONLY its own independent **`🔥 {proj.project_streak}d`** badge on the right — **do NOT put `⚡ XP` badges on Extra Practice cards**.
     - **Classroom Streak & XP**: Driven by `classroomQuestData.classroom_streak` / `classroom_xp` and `cls.my_classroom_streak`, completely isolated from Extra Practice.
     - **Independent Day Counter (`Day 1–7`)**: Calculated per project via `proj.day_in_week || computeDayInWeek(proj.start_date)`. Renaming a project via `PATCH /api/projects/{id}` (`{ title }`) must NEVER reset `start_date`.

3. **Rule 3: Preserve Strict Data Isolation Between Classroom and Extra Class Practice**
   - **Classroom Daily 5-Q Quest**: Uniform cohort set (every student in the class receives the same 5 questions), strictly locked to 1 submission per set (`HTTP 409 Conflict` on duplicate submit). Always surface the 409/error message rather than allowing retries.
   - **Creating New Extra Practice Projects**: `POST /api/projects` must preserve `create_new: isCreatingExtraProject` so new projects create fresh IDs instead of overwriting the active project.
   - **Scoped Bookmarks (`?classroom_id=` vs `?project_id=`)**:
     - Classroom bookmarks MUST pass `?classroom_id=${classroomId}` (otherwise the instructor's `Top Bookmarked` KPI will miss them).
     - Extra Practice bookmarks MUST pass `?project_id=${profile.id}`.
     - The unified **`★ Saved` Folder View** pulls from `GET /api/saved-questions/folders`. Removing items from a folder MUST keep passing `removeSavedQuestion(item.id, folder.classroom_id, folder.project_id)` and calling `refreshSavedFolders()`.

4. **Rule 4: Keep `translate="no"` Protections and Required/Deleted UI Strings**
   - Keep `translate="no"` on the `SQ` logo, `A / B / C / D` option badges, Taiwan building use codes (`H2`, `B4`, etc.), structural materials (`RC`, `Steel`, etc.), and 6-char invite codes so browser auto-translation never corrupts option letters or exam codes.
   - **Do NOT re-introduce removed teacher KPIs or deprecated labels** (verified by automated tests):
     - Never add back: `Cohort Accuracy`, `Weakest Exam Subject`, `Curated Live Bank`, `Error Rate by Design Phase`.
     - Keep publish notices concise: `Published successfully!` and `Saved & published successfully!` (no set-number suffixes like `published Set #`).
     - Keep the Student sub-nav strictly to 3 tabs (`🗂 Projects`, `🏫 Classroom`, `★ Saved ({totalSavedCount})`) — do not bring back the sub-nav project dropdown or extra top workflow buttons.

5. **Rule 5: Target Classroom Selection Must Not Wipe Uploaded PDF Drafts**
   - In the instructor project configurator, changing the **Target Classroom** `<select>` updates ONLY `editClassProj.classroom_id`. Do NOT overwrite other form fields on change; only load an existing classroom's saved brief when the user clicks **`Load Selected Class Brief`**.
   - Keep the `window.confirm(...)` safeguard and state cleanup in `handleDeleteClassroom(cls)`.

---

## 3. 🎨 Safe Styling Zone vs 🔒 Protected Logic Zone (`frontend/index.html`)

| Line Range | Section | Redesign Safety | Guidelines |
| :--- | :--- | :--- | :--- |
| L1–15 | HTML Head & Tailwind CDN | ✅ Safe to extend | Add Google Fonts (e.g., Inter / Noto Sans TC), custom Tailwind theme tokens, or CSS animations |
| L16–155 | Utilities, `TAB_SESSION_KEY` & `apiFetch()` | 🔒 **Do Not Touch** | Preserves `computeDayInWeek`, `getPhaseFromWeek`, `sessionStorage` Bearer auth |
| L156–1358 | React State & API Handlers | 🔒 **Do Not Touch** | Protects multi-project switching, classroom lock, folder sync, Target Classroom, and Delete flows |
| L1359–1585 | `renderTutorialModal()` | 🎨 Safe to restyle | Redesign modal styling freely; keep Role (`Student Guide` / `Teacher Guide`) and Language (`中文` / `EN`) toggles, and never write `localStorage` |
| L1586–1752 | Unauthenticated Sign-In Gate & Demo Bar | 🎨 Safe to restyle | Preserve `username`/`password`/`display_name`/`role` bindings, Demo buttons, and Tutorial button |
| L1753–1992 | Student Drawer, Header & 3-Tab Sub-Nav | 🎨 Safe to restyle | Keep Header showing only `⚡ {accountTotalXp} XP` + Tutorial + Sign Out, and Sub-Nav limited to 3 tabs (`Projects`, `Classroom`, `Saved`) |
| L1994–2786 | Student Views (Projects Hub / Setup / Profile / Quest / Checklist) | 🎨 Safe to restyle | Keep Extra Practice cards showing ONLY `🔥 {proj.project_streak}d` on the right; preserve click handlers and `translate="no"` |
| L2787–2946 | Unified `★ Saved` Project Folders Screen | 🎨 Safe to restyle | Keep `All Folders` label and pass `(item.id, folder.classroom_id, folder.project_id)` on delete |
| L2947–3387 | Student `🏫 Classroom` (Daily 5-Q, Leaderboard, Class Saved) | 🎨 Safe to restyle | Keep `Class Streak` + `Class XP` in Leaderboard; preserve `already_submitted` review lock |
| L3388–4104 | `VIEW B` Instructor 4-Tab Workspace | 🎨 Safe to restyle | Keep `Target Classroom`, `Published successfully!`, `Edit`, `Delete`; do not re-add the 4 deleted KPIs |

---

## 4. Backend API Contract Reference

### Auth & Account Profile
- `POST /api/auth/register` & `POST /api/auth/login` (with header `X-Auth-Mode: bearer`): Returns `{ user, active_project, projects, saved_question_ids, session_token }`. `user.total_xp` is the account-wide cumulative XP.
- `GET /api/auth/me`: Returns current user profile, `user.total_xp`, `active_project`, and full `projects` list.
- `POST /api/auth/logout`: Revokes the server session token; client clears `sessionStorage`.

### Student Extra Class Practice Projects
- `GET /api/projects`: Lists all Extra Class Practice projects owned by the student (each with independent `day_in_week`, `project_streak`, `effective_week`).
- `POST /api/syllabus/parse`: Parses uploaded `.pdf` syllabus into typology, duration/week, and 5 boolean spatial flags (returns sample brief when called with no file).
- `POST /api/projects`: Creates a new Extra Practice project when `create_new: true`; updates an existing project otherwise.
- `PATCH /api/projects/{project_id}`: Renames or updates project settings (sending `{ title }` alone preserves `start_date` and `Day`).
- `POST /api/projects/{project_id}/activate` & `DELETE /api/projects/{project_id}`: Switches active project or deletes an Extra Practice project.
- `POST /api/quest/assemble` & `POST /api/quest/submit`: Assembles a 5-slot practice quest and grades answers server-side, returning updated `account_total_xp` and `project_streak`.

### Unified Saved Question Folders
- `GET /api/saved-questions/folders`: Returns `{ total_count, folders: [{ folder_id, kind, classroom_id, project_id, name, subtitle, items }] }`.
- `POST / DELETE /api/saved-questions/{question_id}?classroom_id=...` or `?project_id=...`.

### Classrooms & Instructor Analytics
- `GET /api/classrooms`: Returns instructor-owned or student-joined classrooms (includes `my_classroom_streak` for students).
- `POST /api/classrooms` / `DELETE /api/classrooms/{classroom_id}` / `PATCH /api/classrooms/{classroom_id}/project`.
- `POST /api/classrooms/join` / `DELETE /api/classrooms/{classroom_id}/leave`.
- `GET /api/classrooms/{classroom_id}/daily-quest`, `POST .../daily-quest/submit`, `POST .../daily-quest/publish`.
- `GET /api/classrooms/{classroom_id}/leaderboard` & `GET /api/classrooms/{classroom_id}/analytics`.

---

## 5. Local Preview & Post-Redesign Verification

### Run Local Dev Server (Do not test via `file://` directly)
```powershell
.venv\Scripts\uvicorn.exe main:app --reload --port 8001
# Open http://127.0.0.1:8001 in your browser
```

### Mandatory Regression Checks After Editing UI
```powershell
.venv\Scripts\python.exe test_auth_and_classrooms.py
.venv\Scripts\python.exe test_exam_bank.py
.venv\Scripts\python.exe test_step1_profile.py
```
All three scripts must exit with `0` and print `PASSED!` before committing or deploying.
