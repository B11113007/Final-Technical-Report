# StudioQuest — Stage 2: Technical Design Review (Items 1 & 3)

> [!NOTE]
> **Language & Scope:** Slide text and diagrams are in **English** (presentation-ready). Oral walkthrough points are in **Traditional Chinese** (`口頭講解重點`). All MVP figures reflect the verified **720 raw MOEX questions → 650 curated MVP question bank**.

---

## Slide 1 · Item 1: The Finalized Task

### Core Task Statement (`Given X → Y → Z`)

> **Given** an architecture studio syllabus PDF (or manual studio parameters: building use group, primary structural material, and studio duration/week), **the system** extracts project constraints via deterministic PDF parsing, maps studio progress to four shared design phases (`S1_Site` → `S4_Detail`), filters a curated Taiwan Architect Licensing Exam bank (`650` items), **and produces** a tailored 5-slot daily micro-learning quest, an actionable studio drawing checklist, and a personal `Important` review bank.

### Slide Bullet Breakdown (English)

- **Problem Addressed:** Architecture students repeatedly miss Taiwan Building Code and construction detailing requirements during studio design until jury reviews (`評圖`), while licensing exam banks (`720` raw MOEX items across 3 years) are unindexed and overwhelming.
- **Input (`X`):**
  - Studio syllabus `.PDF` upload **or** manual setup (`24` official Taiwan building use groups, primary structural material `RC / Steel / Wood / SRC`, `4 / 8 / 16`-week schedule, and optional spatial flags).
  - Student daily answers (`0–3`), `"Mark as Important"` flags, and `user_id` / `project_id`.
- **Computational Operation (`Y`):**
  - **Deterministic Syllabus Parsing:** `pdfplumber` + NFKC text normalization + weighted 24-class typology scoring + negation-aware spatial flag extraction.
  - **Proportional 4-Phase Mapping:** Maps any `4 / 8 / 16`-week studio schedule dynamically to `S1_Site`, `S2_Grid`, `S3_Plan`, and `S4_Detail` (with automatic 7-day calendar progression).
  - **5-Slot Cross-Disciplinary Assembly:** Filters and prioritizes Slot 1 Regulations (typology-first), Slot 2 Construction & Slot 4 Structure (material-priority), Slot 3 Environmental Control (context/physics), and Slot 5 Practical Trivia.
- **Meaningful Output (`Z`):**
  - Personalized 5-question daily micro-quest (`~5 min/day`) with instant design tips.
  - Interactive **Studio Drawing Checklist**, Duolingo-style `1/day` streak & `Day X / 7` progress tracking, and a persistent **Saved Questions (`Important`)** bank.

### 口頭講解重點（繁體中文 · 約 45–60 秒）

1. **核心問題與一句話定義**：
   * 「建築系學生做設計時常常忽略台灣建築法規與構造細節，直到評圖才被老師指出致命錯誤；同時建築師國考題庫龐大、缺乏設計階段脈絡。因此我們的系統設計是：**輸入**設計課題 PDF 或手動建築條件，系統自動判斷設計階段與材料，從精選的 **650 題國考題庫** 中產出每日 **5 題微測驗與繪圖自檢清單**。」
2. **強調為什麼需要程式運算（非靜態題庫）**：
   * 「系統會根據學生的**建築使用類組（台灣官方 24 類組）**、**結構材料（RC／鋼構／木構／SRC）**以及**設計週次（支援 4／8／16 週自動對應 4 大階段）**，動態過濾與排序五個專業維度的題目。」
3. **每日產出與學習閉環**：
   * 「學生每天只要花 5 分鐘作答，就能獲得即時的評圖警語與繪圖檢核表，並可將關鍵題目一鍵存進左側 **Saved Questions（Important）** 抽屜重複複習。」

---

## Slide 2 · Item 3: System Architecture & Data-Flow Diagram

### Diagram B — System Architecture (Offline Batch ETL + Online Runtime)

```mermaid
flowchart TB
    subgraph Offline["Offline Data Ingestion Pipeline (Batch ETL: 720 Raw -> 650 Curated MVP Bank)"]
        MOEX["12 MOEX Licensing Exam PDFs (Years 110, 113, 114 - 720 MCQs)"]
        ETL["Python Batch Classifier (pdfplumber + Multi-Phase / Material / 24-Typology Rules)"]
        QA["Human QA & Filtering (Exam_All_Years_Phase_Classification.xlsx: 650 Valid, Skip 61 Diagram + 9 Calc)"]
        Importer["Batch DB Importer (MVP Next: Merge Official Answer Keys into SQLite)"]

        MOEX -- "Extract stems & options A-D (Unicode NFKC)" --> ETL
        ETL -- "Auto-tag phases, structural_material, typologies & confidence" --> QA
        QA -- "Verified 650 importable items (0 unresolved conflicts)" --> Importer
    end

    subgraph Online["Online Runtime System (Live FastAPI + React SPA)"]
        User["Architecture Student"]
        Browser["Web Frontend SPA (React 18 + Tailwind CSS)"]
        LS["Browser localStorage (user_id, project_id, Saved Questions, Daily Streak & XP)"]

        API["FastAPI REST API (Pydantic Schema Validation)"]
        Parser["Deterministic Syllabus Parser (pdfplumber + 24-Class Scoring)"]
        Engine["5-Slot Recommendation Engine (4-Phase Mapping + Priority + Soft Decay)"]
        DB["SQLite Database via SQLAlchemy (projects, questions, user_question_history)"]

        User -- "Upload .PDF / Edit Profile / Submit Answers / Mark Important" --> Browser
        Browser -- "Save/Load user_id, project_id, Saved Questions[], Streak State" --> LS
        LS -- "Hydrate saved state on page load" --> Browser

        Browser -- "GET /api/typologies" --> API
        API -- "24 official TW building use groups (JSON)" --> Browser

        Browser -- "POST /api/syllabus/parse (PDF multipart)" --> API
        API -- "Run deterministic PDF extraction" --> Parser
        Parser -- "Unified ProjectProfile draft + warnings (JSON)" --> API
        API -- "Pre-filled profile form (JSON)" --> Browser

        Browser -- "POST /api/projects / GET /api/projects/{id} (ProjectProfile JSON)" --> API
        API -- "SQL UPSERT / SELECT project + effective_week" --> DB
        DB -- "Persisted Project record & start_date" --> API

        Browser -- "POST /api/quest/assemble (project_id, week, user_id, material)" --> API
        API -- "Invoke 5-Slot assembly" --> Engine
        Engine -- "Query active phase pools, typology & material priority" --> DB
        DB -- "Candidate question rows" --> Engine
        Engine -- "Tailored 5-question quest (JSON)" --> Browser

        Browser -- "POST /api/quest/submit (quest_id, user_id, results[], is_relevant)" --> API
        API -. "MVP Next: INSERT user_question_history (Soft Decay Weights)" .-> DB
        API -- "XP & submission confirmation (JSON)" --> Browser
    end

    Importer -. "MVP Next: Bulk INSERT 650 curated items + official answers" .-> DB
```

> [!TIP]
> **Implementation Legend for Slides:**
> - **Solid Arrows (`──►`)**: Implemented and verified in our working Proof-of-Concept (`http://127.0.0.1:8001/app`, `Exam_All_Years_Phase_Classification.xlsx` verified at 720/720 zero conflicts).
> - **Dashed Arrows (`- -►`)**: Final MVP completion targets (merging official MOEX answer keys to load all `650` curated items into SQLite, and persisting `user_question_history` for non-zero anti-repetition probability decay).

---

### Component & Integration Summary (For Slide Text)

| Layer / Component | Core Responsibility |
|---|---|
| **Offline Batch ETL (`build_phase_classified_excel.py`)** | Parses 12 MOEX PDFs (`720` MCQs), removes `61` diagram-dependent & `9` heavy-math items, classifies `650` usable items across 4 phases, `RC/Steel/Wood/SRC`, and 24 typologies, and supports human Excel review before DB ingestion. |
| **Frontend SPA (`React 18 + Tailwind CSS`)** | 5-screen student flow (PDF Upload/Manual Setup, 24-Class Profile + Week Ruler, 5-Question Quest, Drawing Checklist, Collapsible `Saved Questions` Drawer) + local streak/bookmark persistence + Demo Admin view. |
| **FastAPI Backend (`main.py` + `schemas.py`)** | Validates all requests/responses via Pydantic Single Source of Truth (`ProjectProfile`), computes Duolingo-style 7-day `effective_week`, and exposes clean REST JSON endpoints. |
| **Syllabus PDF Parser (`syllabus_parser.py`)** | Runs zero-LLM deterministic text analysis (`pdfplumber` + NFKC + title weighting + negation windows) to extract typology, schedule, and spatial flags in sub-second latency. |
| **5-Slot Engine & SQLite (`engine.py` + `models.py`)** | Proportionally maps `4/8/16` weeks into `S1_Site`–`S4_Detail`, prioritizes typology-matched regulations and material-matched structural/construction items, and stores state in SQLite. |

### Significant System Integrations Demonstrated (Rubric Mapping)

1. **File Import & Parsing:** Real-time `.PDF` studio syllabus extraction (`POST /api/syllabus/parse`) + batch parsing of `12` official MOEX exam PDFs.
2. **Substantial Data Transformation:** Unstructured MOEX exam text → normalized JSON → multi-phase / structural material / 24-class taxonomy (`720` → `650` curated dataset).
3. **Database Interaction & Persistent Storage:** `SQLAlchemy` + `SQLite` storing studio projects and curated questions (`+ localStorage` client persistence for streak and `Saved Questions`).
4. **Multi-Component Communication:** Browser SPA ↔ FastAPI REST API (`JSON` over HTTP) ↔ PDF Parser / Recommendation Engine ↔ SQLite.

---

### 口頭講解重點（繁體中文 · 約 60–90 秒）

1. **為什麼拆成 Offline ETL 與 Online Runtime（重要架構亮點！）**：
   * 「整個系統分成上下兩層：上半部是 **Offline 離線資料建庫管線**，下半部是 **Online 線上即時服務**。我們不會讓學生每次開網頁都重讀 12 份考選部 PDF，而是在離線階段先用 Python 批次解析 720 題國考題，完成 4 階段、結構材料與 24 類組標記，並經人工篩除 61 題純圖表題與 9 題繁雜手算題，將 **650 題高品質題庫** 匯入 SQLite 資料庫。」
2. **Online 即時運作流程（指著圖從左到右順一圈）**：
   * 「在線上即時系統中，學生透過瀏覽器上傳設計課題 PDF（或手動設定），前端將 PDF 傳給 FastAPI 的解析模組，秒級回傳 `ProjectProfile` JSON 草稿供確認；確認後存入 SQLite，並呼叫 5-Slot 推題引擎依當週階段與結構材料抽出 5 題。」
   * 「前端同時結合瀏覽器 `localStorage`，負責保存學生的 `Saved Questions（Important）` 收藏清單、每日一次的 Streak 連續紀錄與專案 ID，讓每次重開網頁都能接續上週進度並自動推進週數。」
3. **點出 PoC 與完整 MVP 的銜接（實線 vs 虛線）**：
   * 「圖上**實線**代表我們目前已經實作並跑通的功能（包含 720 題完成分類驗收與前後端即時 API）；兩條**虛線**則是接下來要補完的最後兩塊拼圖：合併官方標準答案將 650 題正式寫入 SQLite，以及加上作答歷史資料表實現非零機率衰減防重複。」
