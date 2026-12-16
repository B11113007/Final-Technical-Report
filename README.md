# StudioQuest — Architectural Code Micro-Learning & Studio Classroom Platform

- **Live Functional MVP (Cloud):** https://studioquest-xt15.onrender.com
- **GitHub Repository:** https://github.com/B11113007/Final-Technical-Report

---

## Project Overview

**StudioQuest** is a cloud-authenticated web platform that embeds Taiwan Architect Licensing Exam (MOEX) preparation directly into architecture school design studios. Instead of isolated rote memorization, the platform parses a studio design brief (`.pdf` or manual configuration), maps the current studio week onto a 4-phase design workflow (`S1_Site → S2_Grid → S3_Plan → S4_Detail`), and delivers tailored 5-question daily quests drawn from **650 curated licensing exam questions**.

The system supports a **dual-workspace architecture** backed by PostgreSQL (Render) or SQLite (local fallback):
- **Classroom Workspace (Instructor-Led Cohort):** Every student in a class answers the exact same daily 5-question set aligned with their instructor's studio brief (locked to 1 submission per set) while the instructor inspects live KPIs, `A/B/C/D` choice distributions, per-student answer logs, and cohort leaderboards.
- **Extra Class Practice Workspace (Student Self-Study):** Students create any number of custom-named practice projects with independent Day counters (`Day 1–7`), independent project streaks, and unlimited 5-slot practice sets—strictly isolated so personal practice never contaminates classroom analytics.

---

## Problem / Context

In architectural education, design studio work and professional licensing exam subjects (building codes, construction, environmental control/MEP, and structural systems) are typically taught and studied in silos:
1. **Disconnected Preparation:** Architecture students memorize regulations without tying them to what they are actively drawing that week (site zoning in Week 1 vs. egress plans in Week 5 vs. waterproofing details in Week 8).
2. **Preventable Desk-Crit Errors:** Without continuous code micro-checks, students repeatedly discover fatal setback, egress, parking, or structural errors late in the design cycle.
3. **Lack of Cohort Visibility for Instructors:** Studio critics have no real-time way to identify which exam subject or code provision most of their studio cohort misunderstands before desk critiques begin.

---

## Target User

| Role | Description & Core Goals |
| :--- | :--- |
| **Architecture Students** | Design studio students who want daily, 5-minute code checks synced with their assigned studio project (`Classroom`), plus custom self-paced practice projects (`Extra Class Practice`) and organized study folders (`Saved`). |
| **Studio Instructors / Critics** | Architecture studio faculty who want to configure a shared class brief, push uniform daily 5-question sets, verify student participation via tamper-proof submissions, and target cohort blind spots before desk crits. |

---

## Input

1. **Studio Brief Upload (`.pdf`) or Manual Studio Configuration:**
   - Project title (customizable by instructor or student)
   - Primary & optional secondary Taiwan Building Use Group (`24` official classes `A1–I`)
   - Primary Structural Material (`RC`, `Steel`, `Wood`, `SRC`, or `ALL`)
   - Studio Duration (`4`, `8`, or `16` weeks) & Current Week (`1–16`)
   - Five spatial feature flags (`has_mezzanine`, `has_basement_parking`, `has_atrium`, `has_mep_plant_rooms`, `requires_barrier_free_units`)
2. **Classroom Management Inputs (Teacher):** Classroom name, target classroom assignment for a PDF/manual brief, and on-demand `Publish New 5-Q Set` trigger.
3. **Authentication & Community Inputs:** Account credentials (`username`, `password`, `display_name`, `student`/`teacher` role) and 6-character classroom join codes (e.g., `ARCH26`).
4. **Student Practice Inputs:** Option selections (`A/B/C/D`), bookmark toggles (`Important` / `Save to Class`), and drawing checklist confirmations.

---

## Processing / Core Function

### 1. Deterministic PDF Brief Parser (`syllabus_parser.py`)
- Uses `pdfplumber` with negation-aware keyword matching (**zero runtime LLM calls**) to extract project title, primary/secondary building typologies, explicit schedule week counts (`4`/`8`/`16` or fallback `8` with warnings), and the 5 spatial feature flags.

### 2. Proportional 4-Phase Studio Mapping & 5-Slot Recommendation Engine (`engine.py`)
Each studio week maps proportionally onto four shared architectural design phases (`S1_Site → S2_Grid → S3_Plan → S4_Detail`). Every daily quest selects 5 questions across 5 dedicated subject slots:

| Slot | Subject Focus | Phase Matching Logic |
| :--- | :--- | :--- |
| **Slot 1** | Building Regulations (`Law_Focus`) | Phase-strict match with current studio week/phase |
| **Slot 2** | Building Construction (`Construction_Focus`) | Phase-strict match with current studio week/phase |
| **Slot 3** | Environmental Control / MEP (`MEP_Context`) | Phase-weighted priority (prefers matching phases, falls back across subject pool) |
| **Slot 4** | Structural Systems (`Structure_Intuition`) | Phase-weighted priority (prefers matching structures & phases, falls back gracefully) |
| **Slot 5** | Practical Trivia (`Practical_Trivia`) | Cross-phase blind-spot filler across general architectural practice |

- **Contextual Scoring & Soft Anti-Repetition Decay:** Candidates are boosted by typology (`5×`), structural material (`4×`), and triggered spatial flags (`3×`), then multiplied by `0.15^k` (`k = cycle_seen`). When a pool is exhausted, `cycle_seen` resets automatically (`0`) so practice never dead-ends.

### 3. Server-Verified Auth, Strict Isolation & Anti-Tamper Grading (`auth.py`, `main.py`)
- Passwords are hashed with `PBKDF2-HMAC-SHA256`; opaque session tokens are stored as `SHA-256` hashes in `user_sessions` and scoped per browser tab via `sessionStorage` (`Authorization: Bearer <token>`, **zero `localStorage`**).
- Grading occurs strictly on the FastAPI backend against verified MOEX answer keys.
- **Classroom Mode:** Enforces 1 submission per daily set (`HTTP 409 Conflict` on duplicates) and tracks isolated `classroom_xp`, `classroom_streak`, and `?classroom_id=` bookmarks.
- **Extra Class Practice Mode:** Allows unlimited sets with independent `start_date` Day counters (`Day 1–7`), independent `project_streak`, `?project_id=` bookmarks, and account-wide cumulative `total_xp`.

---

## Output

- **Student Workspace:**
  - **My Studio Projects Hub (`🗂 Projects`):** Connected Classroom cards + custom-named Extra Class Practice cards showing independent `Week / Total Weeks · Day / 7` and `🔥 Streak` badges, plus header **`⚡ Total XP`** summing lifetime progress across all spaces.
  - **Daily 5-Question Quiz & Drawing Checklist:** Immediate right/wrong feedback with actionable **Pro Tip / Jury Trap** design notes that roll into a post-quest interactive checklist.
  - **Unified Saved Question Folders (`★ Saved`):** Automatically organized into selectable folders per Classroom and per Extra Class Practice project (`All Folders` or per-folder filter).
- **Instructor Workspace:**
  - **Mistake Analytics (`📊`):** 4 actionable KPIs (`Enrolled Students`, `Today's Completion`, `Need Attention`, `Top Bookmarked`), `Error Rate by Subject`, `Live Answer Choice Breakdown (A/B/C/D)` for today's shared 5-Q set, and `Top Most-Missed Questions`.
  - **Student Submissions (`📝`):** Filterable per-student, per-question `A/B/C/D` submission drill-down.
  - **Class Leaderboard (`🏆`) & Classroom Manager (`🏫`):** Live cohort Streak/XP rankings, 6-char invite codes, `Target Classroom` brief configurator, and cascading classroom deletion.
- **In-App Interactive Tutorial (`📖 Tutorial`):** Built-in bilingual (`中文` / `EN`) Student & Teacher guide modal inside the web UI explaining every button, metric, and underlying engine rule.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Client["1. Client Tier (Browser)"]
        UI["React 18 SPA (frontend/index.html)<br/>Student 3-Tab &amp; Teacher 4-Tab Views<br/>Built-in Bilingual Tutorial Modal"]
        TAB["Per-Tab sessionStorage<br/>Bearer Token (Zero localStorage)"]
        UI <--> TAB
    end

    subgraph Server["2. Server Tier (FastAPI :8001)"]
        API["REST API Gateway + Pydantic<br/>CORS &amp; Role Auth Guards"]
        PDF["Deterministic PDF Parser<br/>pdfplumber + Negation Rules"]
        ENG["5-Slot Engine &amp; Grader<br/>4 Phases · 0.15^k Decay · 409 Lock"]
        ORM["SQLAlchemy ORM<br/>Auto Schema Sync"]
        API --> PDF --> ORM
        API --> ENG --> ORM
    end

    subgraph Data["3. Data &amp; Offline Curation Tier"]
        OFF["Offline Curation Pipeline<br/>720 MOEX Qs → AI Tagging + Human Review → 650 Qs"]
        DB[("Cloud PostgreSQL (Render)<br/>or Local SQLite (studioquest.db)<br/>10 Isolated Tables")]
        OFF -->|Seed / Sync| DB
    end

    UI <-->|"HTTPS JSON + Bearer Token"| API
    ORM <-->|"SQL Read / Write"| DB
```

Visual 16:9 architecture & presentation diagrams are included in the repository:
- [System Architecture (16:9)](summary/diagrams/item3_architecture_16x9.html)
- [Workflow (16:9)](summary/diagrams/item2_workflow_16x9.html)
- [Data Flow (16:9)](summary/diagrams/item4_dataflow_16x9.html)
- [Runtime Sequence Diagram v3.2 (16:9)](summary/diagrams/item5_sequence_16x9.html)
- [Cloud Security & Classroom Pitch Diagram (16:9)](summary/diagrams/sharktank_security_classroom_16x9.html)
- [Frontend UI & Logic Guardrails Map (16:9)](docs/FRONTEND_UI_LOGIC_MAP.html)

---

## Technology Stack

| Layer | Technologies Used |
| :--- | :--- |
| **Frontend** | React 18 (UMD), Tailwind CSS (CDN), Babel Standalone JSX, Single-File SPA (`frontend/index.html`) |
| **Backend API** | Python 3.10+, FastAPI (`>=0.115.0`), Uvicorn (`>=0.32.0`), Pydantic (`>=2.9.0`), `python-multipart` |
| **PDF Parsing** | `pdfplumber` (`>=0.11.0`) with deterministic Taiwan building-use regex & negation rules |
| **Database & ORM** | SQLAlchemy (`>=2.0.35`), PostgreSQL via `psycopg[binary]` (`>=3.2.0`) on Render, bundled SQLite (`studioquest.db`) fallback |
| **Security & Auth** | `PBKDF2-HMAC-SHA256` password hashing (`hashlib.pbkdf2_hmac`), `SHA-256` server-side session tokens, per-tab `sessionStorage` Bearer auth |
| **Cloud Deployment** | Render Blueprint (`render.yaml` — Managed Python Web Service + Render Free PostgreSQL) |
| **Testing & Offline Prep** | FastAPI `TestClient` (`httpx`), `openpyxl` (offline MOEX Excel curation pipelines) |

---

## Installation / Setup Instructions

### Prerequisites
- Python **3.10+** (verified with Python 3.12 / 3.13)
- `pip` package manager

### 1. Clone the Repository
```bash
git clone https://github.com/B11113007/Final-Technical-Report.git
cd Final-Technical-Report
```

### 2. Create & Activate a Virtual Environment (Recommended)
```bash
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Start the Local Application Server
```bash
uvicorn main:app --host 127.0.0.1 --port 8001 --reload
```
On first boot with no `DATABASE_URL` set, `bootstrap.py` automatically connects to the bundled `studioquest.db` (containing all 650 curated MOEX questions and demo cohort data).

Open **`http://127.0.0.1:8001`** (or **`http://127.0.0.1:8001/app`**) in your browser. *(Do not open `frontend/index.html` via `file://` without running the backend server.)*

### 5. Run Automated Verification Tests
```bash
python test_auth_and_classrooms.py
python test_exam_bank.py
python test_step1_profile.py
```

---

## How to Use the Application

### Built-In Demo Credentials
- **Classroom Invite Code:** `ARCH26` (`NTUST Arch Studio IV`)
- **Demo Student:** `student@studioquest.edu` / Password: `demo1234` *(or click **🎓 Demo Student**)*
- **Demo Teacher:** `teacher@studioquest.edu` / Password: `demo1234` *(or click **🏫 Demo Teacher**)*

> **Multi-Tab Demo Tip:** Because StudioQuest isolates sessions per browser tab using `sessionStorage`, you can open **Tab 1 as Demo Teacher** and **Tab 2 as Demo Student** inside the exact same browser window to watch live submissions update instructor analytics in real time.

### Student Workflow
1. **Open `🗂 Projects` Hub (Home Screen):** View joined **`🏫 Classrooms`** and custom **`⚡ Extra Class Practice`** projects, or join a classroom with its 6-character code (`ARCH26`).
2. **Complete Classroom Quest (`🏫 Classroom`):** Answer today's shared 5-question set once per set to build your isolated **`Class Streak`** and **`Class XP`** on the **`🏆 Class Leaderboard`**.
3. **Create Custom Practice Projects (`+ New Extra Practice Project`):** Assign any custom project name (renaming preserves your `Day` counter), upload a `.pdf` syllabus or configure typology/material/weeks manually, and practice unlimited sets with independent `🔥 Streak` and `Day 1–7` tracking. Total earned XP accumulates in the top header (**`⚡ Total XP`**).
4. **Review Bookmarks (`★ Saved`):** Switch between **`📁 All Folders`**, classroom folders, and individual Extra Practice project folders in one unified view.
5. **Need Help Anytime?** Click **`📖 Tutorial`** in the sign-in screen, top header, or left drawer for an interactive bilingual explanation of every UI element.

### Instructor Workflow
1. **Create or Manage Classrooms (`🏫 Classrooms & Project`):** Create a new studio classroom (automatically generating a 6-character invite code and Set #1 of today's quest), or delete finished classrooms with **`Delete`**.
2. **Assign Briefs via `Target Classroom`:** Select the destination **`Target Classroom`**, upload a studio `.pdf` or set typology/material/weeks, and click **`Save & Publish New 5-Q Set →`** (`Published successfully!`).
3. **Inspect Live Mistake Analytics (`📊` & `📝`):** Check `Enrolled Students`, `Today's Completion`, `Need Attention`, `Top Bookmarked`, `Error Rate by Subject`, and `Live Answer Choice Breakdown (A/B/C/D)`, then expand **`📝 Student Submissions`** to inspect each student's exact answers.

---

## AI / Agent Development

StudioQuest combines **human domain ownership** with **AI-assisted data engineering** and **Google Antigravity agentic software development**:

1. **Human-Provided Domain Data, Taxonomy & Core Push Logic:**
   - All example studio assignment PDFs (`assignment sheet/`) and official Taiwan Architect Licensing Exam (MOEX) past exam PDFs & answer keys were curated and supplied by human architecture students.
   - The **4-phase proportional studio progression (`S1_Site → S4_Detail`)**, **5-Slot subject allocation & push/decay logic** (Slot 1–2 phase-strict law/construction, Slot 3–4 phase-weighted MEP/structure, Slot 5 blind-spot trivia, typology/material/flag weights, and `0.15^k` decay), and **Classroom vs. Extra Class Practice isolation model** were specified through human domain expertise.
2. **AI-Assisted Offline Question Tagging + Human Verification (`720 → 650` Questions):**
   - Offline scripts (`classify_exam_questions.py`, `build_ai_labeled_excel.py`, `audit_questions.py`) used AI assistance to tag historical exam items with building typologies, studio phases, weekly targets, structural materials, and actionable jury/design tips.
   - Every item underwent human review and verification against official MOEX keys (`Step2_Question_Review_Report.xlsx`), filtering out 61 diagram-dependent and 9 calculation-heavy items to retain **650 verified text questions**.
3. **Full-Stack Web Application Development with Google Antigravity:**
   - The web application ([main.py](main.py), [auth.py](auth.py), [database.py](database.py), [models.py](models.py), [schemas.py](schemas.py), [engine.py](engine.py), [bootstrap.py](bootstrap.py), [syllabus_parser.py](syllabus_parser.py), [frontend/index.html](frontend/index.html)), cloud Render deployment blueprint ([render.yaml](render.yaml)), automated test suites, and frontend handoff documentation were collaboratively engineered and iteratively verified using **Google Antigravity**.
4. **Deliberate Zero-LLM Runtime Architecture:**
   - **No generative AI or LLM API is called when users browse or take quizzes.** The live runtime relies exclusively on deterministic parsing, SQL queries, weighted scoring, and verified MOEX answer keys—eliminating token exhaustion risks, minimizing latency, and guaranteeing zero hallucinated exam answers.

---

## Known Limitations

1. **Text-Only Question Bank:** The 650 active questions exclude 61 MOEX questions that require embedded architectural diagrams or complex calculations (`is_active = 0` / filtered during import), as image rendering per question stem is not yet supported.
2. **Taiwan Licensing & Jurisdiction Scope:** Both the 24 building use-group rules (`A1–I`) in `syllabus_parser.py` and the MOEX question bank target Taiwan architectural regulations and Traditional Chinese studio syllabi.
3. **Rule-Based PDF Boundary Misclassification:** Keyword/negation rules in the PDF parser may misclassify unusual phrasing or scanned image-only PDFs lacking selectable text; users can manually override all extracted fields in the Project Profile screen.
4. **Static Studio Weekly Schedule Assumption:** The recommendation engine maps weeks uniformly across 4 consecutive phases (`S1_Site → S4_Detail`); non-linear studio schedules (e.g., jumping back to site massing mid-semester) require manually adjusting the active week slider.
5. **Render Free Tier Cold Starts:** When hosted on Render's Free Web Service plan, the instance spins down after inactivity and takes ~30–50 seconds to wake on the first HTTP request.

---

## Future Development

1. **Diagram-Enabled Question Support:** Host clean SVG/PNG figures for the 61 diagram-based exam questions and support rich image stems inside the quiz UI.
2. **Cross-Semester Longitudinal Mistake Tracking:** Track student mastery improvement across multiple studio courses (`Studio I → V`) and generate personalized pre-exam weak-topic sprint packs.
3. **Multi-Jurisdiction Code Packs:** Modularize building classification schemas so schools outside Taiwan (e.g., IBC / ADA / Eurocode) can swap in local code banks.
4. **OCR Support for Scanned Studio Briefs:** Add optional server-side or pre-upload OCR fallback for image-only syllabus PDFs.
5. **Custom Question Authoring by Instructors:** Allow teachers to supplement the 650 MOEX questions with custom studio-specific multiple-choice items.

---

## Technical Appendices

### Appendix A: API Documentation

When running locally, interactive Swagger UI documentation is available automatically at **`http://127.0.0.1:8001/docs`**.

| Group | Method & Endpoint | Purpose |
| :--- | :--- | :--- |
| **App & Health** | `GET /`, `GET /app`, `GET /health` | Serve SPA (`frontend/index.html`) & health probe |
| **Auth & Profile** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Account creation, salted PBKDF2 login, per-tab Bearer sessions, profile + `user.total_xp` |
| **Typologies & PDF** | `GET /api/typologies`, `POST /api/syllabus/parse` | List 24 Taiwan use groups; parse uploaded studio brief `.pdf` |
| **Extra Practice Projects** | `GET /api/projects`, `POST /api/projects`, `GET /api/projects/{id}`, `PATCH /api/projects/{id}`, `POST /api/projects/{id}/activate`, `DELETE /api/projects/{id}`, `POST /api/projects/{id}/reset-history` | Manage multiple independent practice projects (`create_new`, custom naming, independent `day_in_week` & `project_streak`) |
| **Extra Practice Quests** | `POST /api/quest/assemble`, `POST /api/quest/submit` | Assemble 5-slot quest; grade server-side & return `account_total_xp` + `project_streak` |
| **Saved Bookmarks** | `GET /api/saved-questions/folders`, `GET /api/saved-questions`, `POST / DELETE /api/saved-questions/{qid}` | Scoped bookmarks (`?classroom_id=` or `?project_id=`) & unified project folder grouping |
| **Classrooms & Instructor** | `GET/POST /api/classrooms`, `DELETE /api/classrooms/{id}`, `PATCH /api/classrooms/{id}/project`, `POST /api/classrooms/join`, `DELETE /api/classrooms/{id}/leave` | Classroom lifecycle, invite codes, Target Classroom project assignment, cascading delete |
| **Cohort Quest & Analytics** | `GET /api/classrooms/{id}/daily-quest`, `POST .../submit`, `POST .../publish`, `GET .../leaderboard`, `GET .../analytics` | Shared 5-Q cohort sets, `409` duplicate lock, live `A/B/C/D` stats & per-student submission drill-down |

### Appendix B: Data Schema (`models.py`)

| Table | Primary Key | Key Columns & Purpose |
| :--- | :--- | :--- |
| `users` | `id` (`Text`) | `username`, `display_name`, `role` (`student`/`teacher`), `password_hash`, `xp`, `streak_count`, `active_project_id` |
| `user_sessions` | `token_hash` (`Text`) | `user_id`, `expires_at` (`SHA-256` hashed opaque session tokens) |
| `projects` | `id` (`Text`) | `owner_id`, `title`, `typology_primary/secondary`, `structural_material`, `current_week`, `total_weeks`, `start_date`, `features`, `project_xp`, `project_streak`, `last_completed_date` |
| `questions` | `id` (`Text`) | `subject`, `year`, `stem`, `options`, `answer`, `typologies`, `phases`, `target_weeks`, `slot_role`, `feature_trigger`, `structural_material`, `tier`, `design_tip` |
| `user_question_history` | `id` (`Integer`) | `user_id`, `project_id`, `question_id`, `seen_count`, `cycle_seen`, `correct_count`, `wrong_count`, `is_relevant` |
| `saved_questions` | `id` (`Integer`) | `user_id`, `question_id`, `classroom_id` (nullable), `project_id` (nullable) |
| `classrooms` | `id` (`Text`) | `name`, `description`, `join_code` (6-char unique), `teacher_id`, `project_id` |
| `classroom_members` | `id` (`Integer`) | `classroom_id`, `user_id`, `classroom_xp`, `classroom_streak`, `last_completed_date` |
| `classroom_daily_quests` | `id` (`Text`) | `classroom_id`, `quest_date`, `set_number`, `week`, `phase`, `question_ids` (JSON list of 5 IDs) |
| `classroom_submissions` | `id` (`Text`) | `classroom_id`, `daily_quest_id`, `user_id`, `score`, `xp_earned`, `details_json` (per-question choice & correctness) |

### Appendix C: Dependency Information

Backend Python packages ([requirements.txt](requirements.txt)):
- `fastapi>=0.115.0`
- `uvicorn>=0.32.0`
- `sqlalchemy>=2.0.35`
- `pydantic>=2.9.0`
- `python-multipart>=0.0.12`
- `pdfplumber>=0.11.0`
- `psycopg[binary]>=3.2.0`
- `openpyxl>=3.1.5`
- `httpx>=0.27.0`

Frontend runtime libraries loaded via CDN inside [frontend/index.html](frontend/index.html):
- Tailwind CSS (`https://cdn.tailwindcss.com`)
- React 18 & ReactDOM 18 (`unpkg.com`)
- Babel Standalone (`unpkg.com`)

### Appendix D: Hardware Requirements

- **Runtime Client:** Any desktop or mobile browser (Chrome, Edge, Safari, Firefox) with standard internet access; **no GPU or dedicated hardware required**.
- **Local Server:** Any standard laptop/PC with **Python 3.10+** and `< 250 MB` free disk space (zero local ML model weights or LLM inference).

### Appendix E: Example Files

- **Curated Exam Database:** `studioquest.db` (650 curated MOEX questions + pre-seeded `ARCH26` demo classroom & cohort submissions)
- **Sample Studio Brief PDFs (`assignment sheet/`):**
  - `assignment sheet/112-2 中山青年共享公寓設計.pdf` *(Zhongshan Co-Living Apartment Studio)*
  - `assignment sheet/113設計題目一.pdf` *(Religious / Sacred Space Studio)*
  - `assignment sheet/AD3 題目二 牯嶺街親子劇場設計 2023.pdf` *(Guling Street Family Theater Studio)*
  - `assignment sheet/AD4 題目二台科大數位構築中心 2024.pdf` *(NTUST Digital Fabrication Center Studio)*
  - `assignment sheet/建築物使用類組使用項目舉例.pdf` *(Taiwan Building Use-Group Reference Sheet)*
- **Frontend Redesign Handoff Docs (`docs/`):**
  - [docs/FRONTEND_REDESIGN_HANDOFF.md](docs/FRONTEND_REDESIGN_HANDOFF.md)
  - [docs/FRONTEND_UI_LOGIC_MAP.html](docs/FRONTEND_UI_LOGIC_MAP.html)

### Appendix F: Configuration Instructions

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DATABASE_URL` | Empty → `sqlite:///./studioquest.db` | Automatically normalizes `postgres://` or `postgresql://` into `postgresql+psycopg://` for Render Managed PostgreSQL (`database.py`). |
| `STUDIOQUEST_COOKIE_SECURE` | `"0"` (`false`) | Set to `"1"` on HTTPS deployments when optional `HttpOnly` cookie mode is used (per-tab `X-Auth-Mode: bearer` header works in both HTTP localhost and HTTPS Render). |
| **Render Blueprint (`render.yaml`)** | Managed deployment | Provisions the `studioquest` Python web service (`uvicorn main:app --host 0.0.0.0 --port $PORT`) linked to the `studioquest-db` Free PostgreSQL database. |
