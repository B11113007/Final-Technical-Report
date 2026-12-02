# StudioQuest — Stage 2: Technical Design Review (Complete Member A Deck)

> [!NOTE]
> - **簡報文字**：全英文、精簡條列與寬螢幕清晰圖表，方便直接放進 16:9 簡報。
> - **中文口頭講稿與原理理解**：每頁皆附繁體中文深度解說，讓您徹底掌握每個技術環節再上台。
> - **組別整合順序**：Slide 1 (Item 1) → Slide 2 *(Member B Workflow)* → Slide 3–5 (Items 3–5) → Slide 6 *(Member B UI Screenshots)* → Slide 7–10 (Items 7–10)。

---

## Slide 1 · Item 1: The Finalized Task

### Slide Content (English)

> **Given** an architecture studio syllabus `.PDF` (or manual parameters: building use group, structural material, and studio week), **the system** extracts project constraints via deterministic parsing, maps progress into 4 shared design phases (`S1_Site` → `S4_Detail`), filters a curated Taiwan Architect Licensing Exam bank (`650` items), **and produces** a tailored 5-slot daily quest, a studio drawing checklist, and a personal `Important` review bank.

- **Input (`X`):** Studio syllabus PDF or manual profile (`24` TW use groups, `RC / Steel / Wood / SRC`, `4 / 8 / 16` weeks) + daily user answers.
- **Operation (`Y`):** Rule-based PDF parsing (`pdfplumber`), proportional 4-phase mapping, and 5-slot cross-disciplinary recommendation.
- **Output (`Z`):** 5 personalized daily questions (`~5 min`), instant design tips, drawing checklist, daily streak, and `Saved Questions`.

### 中文口頭講稿與原理理解（約 45 秒）

1. **為什麼要做這套系統？**
   建築系學生做設計常常遇到一個痛點：平面圖或結構配置畫到一半，一直等到評圖才被老師抓出「走道淨寬不夠」、「單側剪力牆會扭轉」等法規與構造失誤；另一方面，考選部歷屆建築師國考有好幾百題，學生想練習卻不知該從哪題讀起。
2. **這頁要講清楚的核心運算邏輯（`Given X → Y → Z`）**：
   我們的系統不是單純的靜態題庫網站。只要學生**輸入**設計課課題 PDF（或手動設定建築使用類組、主要結構材料與目前第幾週），系統就會在後端**動態運算**，自動將設計進度對應到 4 大設計階段，並從精選過的 **650 題國考題庫** 中，毎日精準配出 5 題跨科題組，最後**輸出**即時解析、繪圖檢核清單以及可收藏複習的 `Important` 題庫。

---

## [整合插槽] Slide 2 · Item 2: Proposed Workflow *(由前端組員 Member B 負責)*

> 此頁放 **Member B 繪製的 Workflow Diagram**（涵蓋 `Upload PDF` / `Manual Setup` 分支、`Invalid PDF` 錯誤路徑、確認規格、5 題作答、`Mark as Important` 與 Checklist / Saved Questions）。

---

## Slide 3 · Item 3: System Architecture (Simplified)

### Diagram B — System Architecture & Data Flow (16:9 Clean Version)

```mermaid
flowchart LR
    subgraph Offline["Offline Batch ETL (720 Raw -> 650 Curated)"]
        MOEX["12 MOEX Exam PDFs"] -- "720 Raw MCQs" --> ETL["Python Classifier & QA"]
    end

    subgraph Online["Online Runtime System"]
        User["Student"] -- "PDF / Answers" --> UI["React Web App"]
        UI -- "Streak & Saved Qs" --> LS["localStorage"]
        UI -- "PDF & JSON REST" --> API["FastAPI API"]
        API -- "Parse PDF Bytes" --> Parser["PDF Parser (pdfplumber)"]
        API -- "Select 5-Slot Quest" --> Engine["5-Slot Engine"]
        Engine -- "Query Pools & Save Project" --> DB["SQLite (SQLAlchemy)"]
    end

    ETL -. "MVP: Bulk Load 650 Items + Answers" .-> DB
```

> **Diagram Legend:** **Solid arrows (`──►`)** = Live in working PoC (`http://127.0.0.1:8001/app`). **Dashed arrow (`- -►`)** = Next MVP batch import (`650` curated items + official MOEX answers into SQLite).

### Component Summary (English Slide Table)

| Component | Role & Transferred Data |
|---|---|
| **Offline Batch ETL** | Parses `12` MOEX PDFs (`720` items), filters `61` diagram & `9` heavy-math items, tags `650` items by phase, material & typology. |
| **React Web App + `localStorage`** | Handles PDF upload, 24-class & week-ruler UI, 5-question quiz, Duolingo `1/day` streak, and `Saved Questions` drawer. |
| **FastAPI + Parser + 5-Slot Engine** | Validates JSON schemas (`Pydantic`), parses syllabus PDFs (`pdfplumber`), computes `effective_week`, and prioritizes 5-slot pools. |
| **SQLite Database** | Stores studio `projects` and curated `questions` (`+ MVP: user_question_history` for anti-repetition soft decay). |

### 中文口頭講稿與原理理解（約 60 秒）

1. **為什麼系統分成「左邊 Offline」和「右邊 Online」？（重要架構思維）**：
   * 正常網站並不會每次有學生連進來，就現場重讀 12 份考選部 PDF 並重跑 720 題分類——那樣網站會卡死。
   * 所以我們採用業界標準的雙層設計：**左側（Offline Batch ETL）** 在上線前先用 Python 批次把 720 題國考題洗乾淨（去除 61 題純圖表題、9 題繁雜手算題），標記好設計階段、材料與類組後存成 650 題精選庫（虛線表示下一步合併官方標準答案後批次寫入 SQLite）。
   * **右側（Online Runtime）** 才是學生每天打開網頁即時互動的系統：學生從瀏覽器操作 React 前端，透過 REST JSON 與 FastAPI 溝通，即時呼叫 `pdfplumber` 解析課題 PDF，並由 5-Slot 推薦引擎向 SQLite 查詢符合當週階段的題目。
2. **瀏覽器 `localStorage` 與後端 SQLite 如何分工？**
   * SQLite 存的是**核心業務資料**（專案設定、設計週次、題庫與日後的作答歷史）；瀏覽器 `localStorage` 則用來記住個人裝置狀態（`user_id`、`project_id`、收藏的 `Important` 題目與每天一次的 Streak 連續天數），做到不需帳號密碼也能保留個人進度。

---

## Slide 4 · Item 4: Data Flow & Transformation

### Slide Content (English)

| Stage | Input | Transformation / Logic | Output |
|---|---|---|---|
| **1. Exam Ingestion** *(Offline)* | `12` MOEX Exam PDFs (`720` items) | NFKC normalization, `61` diagram + `9` calc removal, multi-phase / material / 24-class tagging | `650` Curated Bank (`0` unresolved) |
| **2. Syllabus Parsing** *(Online)* | Uploaded `.PDF` bytes | Font-size title detection, `24`-class weighted scoring, negation-window feature flags | `ProjectProfile` JSON (`+ warnings[]`) |
| **3. Schedule Mapping** *(Online)* | `total_weeks` (`4/8/16`) + `start_date` | Calendar elapsed days (`effective_week`) + proportional quarter mapping (`S1`–`S4`) | Active Phase (`e.g. S2_Grid`) |
| **4. Quest Assembly** *(Online)* | Phase + `typology` + `structural_material` | Slot 1 typology priority, Slot 2/4 material priority, Slot 3/5 matching & filtering | `5`-Slot JSON (`options_list[]`, `correct_index`) |

### Sample Runtime JSON Exchange (Trimmed for Slide)

```json
// Browser -> POST /api/quest/assemble
{ "project_id": "proj_ntust_01", "week": 4, "structural_material": "RC" }

// FastAPI -> Browser (One Question Card)
{
  "quest_role": "Slot_2_Construction_Focus",
  "phase": "S2_Grid",
  "stem": "地下室開挖工程採用連續壁作為擋土兼永久地下外牆時...",
  "options_list": ["A...", "B...", "C...", "D..."],
  "correct_index": 1
}
```

### 中文口頭講稿與原理理解（約 45 秒）

這頁主要展示資料如何在整個系統中「從非結構化文字轉換成結構化設計任務」：
1. **第一步（離線題庫清洗）**：考選部 PDF 原本是純排版文字，甚至含有特殊選項字元符號；我們透過 Unicode 正規化與多階段規則引擎，把它轉換成帶有階段、結構材料（Wood/Steel/RC）與建築類組標籤的結構化資料表。
2. **第二步（課題 PDF 轉統一格式）**：學生上傳設計課題 PDF 後，解析器用字體大小抓出設計題目名稱，再用關鍵字加權與否定詞檢查（例如「不需設地下停車場」會被排除），輸出跟手動表單**完全一致**的 `ProjectProfile` JSON。
3. **第三／四步（階段換算與配題）**：最後把 4／8／16 週等比例換算成 4 大階段（`S1_Site`–`S4_Detail`），並依照該階段篩出 Slot 1–5 的 JSON 題組回傳給 React 渲染。

---

## Slide 5 · Item 5: Important Runtime Sequence

### Diagram C — End-to-End Runtime Sequence (With Alternative & Error Paths)

```mermaid
sequenceDiagram
    actor S as Student
    participant UI as React Web App
    participant API as FastAPI Server
    participant Logic as PDF Parser / 5-Slot Engine
    participant DB as SQLite DB

    S->>UI: Upload Studio .PDF
    alt Invalid File Format (non-PDF)
        UI-->>S: Show format error (stay on Step 1)
    else Valid PDF
        UI->>API: POST /api/syllabus/parse (PDF)
        API->>Logic: Extract title, typology, weeks, flags
        Logic-->>API: ProjectProfile + warnings[]
        API-->>UI: 200 OK (Pre-filled draft JSON)
    end

    S->>UI: Confirm typology, material & week
    UI->>API: POST /api/projects (ProjectProfile JSON)
    API->>DB: UPSERT project + start_date
    DB-->>API: Saved Project (effective_week)
    API-->>UI: 200 OK (Saved Project JSON)

    UI->>API: POST /api/quest/assemble (project_id, week)
    alt Backend Unreachable
        API--xUI: Network Error / Timeout
        UI-->>S: Show error alert + Retry button
    else Success
        API->>Logic: Filter S1-S4, typology & material pools
        Logic->>DB: SELECT candidate questions
        DB-->>Logic: Matched rows
        Logic-->>API: 5-Slot Quest JSON
        API-->>UI: 200 OK (5 questions + answers)
    end

    S->>UI: Answer 5 Qs & click Mark as Important
    UI->>API: POST /api/quest/submit (results[], is_relevant)
    API-->>UI: 200 OK (XP earned)
    Note over UI: Save Important Qs & 1/day Streak to localStorage
```

### 中文口頭講稿與原理理解（約 60 秒）

這張時序圖說明了系統執行時期「誰在什麼時候跟誰溝通」，特別補充了**替代與錯誤分支（`alt` 區塊）**：
1. **檔案防呆（第一個 `alt`）**：當學生不小心拖錯檔案（例如 `.3dm` 模型檔或圖片），前端會在送出 API 前就先攔截並顯示錯誤訊息；確認是 `.PDF` 才會送進後端 `/api/syllabus/parse` 解析，若有缺漏（如 PDF 沒寫進度表）也會回傳 `warnings` 提醒學生手動微調。
2. **建立專案與儲存起算日**：學生確認建築類組（24 類）、結構材料與週次後，`POST /api/projects` 會把資料存進 SQLite，並記下 `start_date`，讓系統之後每 7 天自動推進一週。
3. **組裝題庫與斷線處理（第二個 `alt`）**：按下開始後呼叫 `/api/quest/assemble`；如果後端暫時連不上，我們已刻意拿掉靜默假題庫模式，會清楚跳出錯誤警告與 `Retry` 按鈕，確保資料真實性。
4. **答題提交與本機同步**：最後完成 5 題呼叫 `/api/quest/submit` 結算 XP，同時更新瀏覽器 `localStorage` 中的 `Saved Questions` 與每天最多加一的 Duolingo Streak。

---

## [整合插槽] Slide 6 · Item 6: Interface & Interaction Design *(由前端組員 Member B 負責)*

> 此頁放 **Member B 截圖與標註的 5 個核心介面**：(1) Upload & Error State、(2) Project Profile 含 24 類組／材料／週次刻度尺 (`Day X/7`)、(3) Daily Quest 含 `Mark as Important`、(4) Study Checklist、(5) 左側可收合 `Saved Questions` 抽屜。

---

## Slide 7 · Item 7: Selected Technology Stack & System Integrations

### Technology Stack (Slide Table)

| Layer | Selected Stack | Why Chosen |
|---|---|---|
| **Frontend UI** | **React 18 + Tailwind CSS** (Single-File SPA) | Rapid interactive UI, collapsible drawer & clean state updates with zero build overhead. |
| **Client State** | **Browser `localStorage`** | Instant zero-login persistence for `user_id`, `project_id`, `Saved Questions`, and `1/day` streak. |
| **Backend API** | **FastAPI + Pydantic** (Python 3.13) | Fast async REST routing, strict JSON validation (`ProjectProfile`), auto-generated `/docs`. |
| **PDF Parsing** | **`pdfplumber` + Deterministic Rules** | Sub-second offline extraction, Unicode NFKC handling, **zero LLM cost / latency**. |
| **Database** | **SQLite + SQLAlchemy ORM** | Zero-setup relational persistence for studio projects, exam pools, and future answer history. |

### Satisfied System Integrations (Rubric Alignment)
- **File Import / Parsing:** Live studio syllabus `.PDF` upload + batch ingestion of `12` MOEX exam PDFs.
- **Database Interaction & Persistent Storage:** SQLite (`projects`, `questions`) + client `localStorage`.
- **Substantial Data Transformation:** Unstructured exam text → `650`-item multi-phase / material / 24-typology dataset.
- **Multi-Component Communication:** React SPA ↔ FastAPI JSON REST API ↔ Parser / Recommendation Engine ↔ SQLite.

### 中文口頭講稿與原理理解（約 45 秒）

如果老師問「**為什麼這樣選技術？為什麼 PDF 解析不用 ChatGPT / LLM API？**」，可以這樣回答：
1. **為什麼 PDF 解析用 `pdfplumber` 規則引擎而不用 LLM API？**
   因為設計課大綱跟國考題庫都有高一致性的關鍵字特徵，用本地規則引擎解析只要不到一秒、**100% 離線可用、零 API 費用，也不會有金鑰外洩或配額用盡問題**；同時用 Pydantic Schema 嚴格把關資料格式，確保 PDF 自動擷取跟手動輸入產出完全一樣的結構。
2. **為什麼前後端選 React Single-File + FastAPI + SQLite？**
   SQLite 不需架設獨立資料庫伺服器就能穩定保存專案與題庫；FastAPI 內建自動型別驗證與 API 文件（`/docs`），讓前後端能用極快速度完成聯調。

---

## Slide 8 · Item 8: Working Proof-of-Concept (Live Demo Script)

### 60-Second Live Walkthrough (`http://127.0.0.1:8001/app`)

1. **Upload Real Syllabus PDF (`~10s`):** Drop `112-2 中山青年共享公寓設計.pdf` → `POST /api/syllabus/parse` auto-fills Title, `H2`, and 8-week schedule *(also demo invalid `.3dm` file error)*.
2. **Adjust Studio Parameters (`~10s`):** Show 24 Taiwan use groups dropdown, select structural material (`RC` / `Steel`), click Week Ruler (`Week 4 / 8 · Day 1 / 7`).
3. **Run 5-Slot Daily Quest (`~20s`):** Call `POST /api/projects` + `POST /api/quest/assemble` → answer questions, view instant feedback tips, click **`☆ Mark as Important`**.
4. **Checklist & Daily Streak (`~10s`):** Finish 5th question → `POST /api/quest/submit` → show checklist & verify starting a second set on the same day **keeps Streak at +1/day**.
5. **Saved Questions Drawer (`~10s`):** Open top-left **`☰` drawer** → enter **`★ Saved Questions`** → toggle `Show Answer` to review starred questions.

### 中文口頭講稿與原理理解（Demo 配合重點）

現場展示時建議**一人操作畫面（Member B）、一人旁白解說後端正在發生什麼事（Member A）**：
* 丟入真實的台科大設計課 PDF 時，點出後端正在即時跑 `pdfplumber` 文字正規化與 24 類組評分，不是寫死的假資料。
* 在 Step 2 可以刻意示範切換成 `16 Weeks` 或點選底部的 `W1`、`W8` 刻度，說明系統如何自動對應 `Day 1 / 7` 與後端 4 大階段。
* 在 Step 3 作答時點擊右上角 `☆ Mark as Important`，最後打開左側平常收合的抽屜展現收藏複習功能，強調「一天只有一次 Streak，多刷不會洗天數」。

---

## Slide 9 · Item 9: Proposed Minimum Viable Product (`Required MVP` vs. `Extended Goals`)

### Scope Matrix (English Slide Table)

| Required MVP Features *(Must Work for Final Submission)* | Extended Goals *(Stretch Goals — Not Required for Core Concept)* |
|---|---|
| • Studio syllabus PDF parser + manual profile setup (`24` TW use groups, structural materials, `4/8/16` weeks) | • **Live Instructor/Admin Analytics Backend** *(currently Demo UI only)* |
| • **Batch import of `650` curated MOEX items** *(with official answer keys)* into SQLite | • Multi-user authentication accounts & cloud database deployment |
| • **4-Phase × 5-Slot recommendation engine** *(typology-first law, material-priority construction/structure, empty-pool trivia fallback)* | • Image cropping & hosting for the `61` diagram-dependent (`D_真缺圖`) MOEX items |
| • **Persistent `user_question_history`** for non-zero soft anti-repetition decay & per-pool cycle reset | • LLM-generated per-question studio design tips & Rhino/Revit plugin sync |
| • **Customizable `3–8` daily question count** + Saved Questions drawer + Duolingo `1/day` streak | • Cross-cohort leaderboards & automated Friday desk-crit PDF reports |

### 中文口頭講稿與原理理解（約 45 秒）

老師明確要求 MVP 必須區分「**核心必做功能**」與「**進階延伸目標**」，這頁要展現你們對開發範疇的精準控管：
* **左側 Required MVP** 全部圍繞著我們的核心價值：**學生端完整閉環**——題目分類已經在 Stage 2 定案為 650 題（零未決衝突），接下來補上考選部官方標準答案匯入 SQLite，加上記錄個人作答歷史（實現看過降權重但不歸零的防重複機制）與每日 3–8 題自訂，就能構成一套完整可運行的產品。
* **右側 Extended Goals** 則誠實列出超出目前必要範圍的項目：例如畫面右上角已經做出展示樣貌的**教師後台**（真實串接需要多學生帳號與雲端資料庫）、61 題純圖表題的裁圖工程，以及日後用 AI 補齊每題客製化評圖警語。

---

## Slide 10 · Item 10: Major Technical Risks & Limitations

### Risks & Mitigations (English Slide Table)

| Risk / Limitation | Impact | Planned Mitigation |
|---|---|---|
| **1. Studio PDF Layout Variance** | Heterogeneous syllabus formats across schools may miss dates or features. | Deterministic scoring outputs confidence `warnings[]`, allowing quick 3-sec manual edits or skipping PDF entirely. |
| **2. `61` Diagram-Dependent MOEX Items** | ~8.5% of raw licensing questions require architectural drawings/charts to solve. | Automatically flagged as `D_真缺圖` and excluded from MVP (retaining `650` high-confidence text-complete items). |
| **3. Small Single-Phase Pools** *(e.g. `S1` Construction = 11 Qs)* | Users could finish a 2-week phase pool early and fall back to off-topic trivia. | **Non-zero decay (`0.15^k`) + pool-level cycle reset** keeps questions on-phase (`General_Trivia` fallback only if DB count is literally `0`). |
| **4. Missing Design Tips on Raw Exam Bank** | Newly imported `650` MOEX items initially lack custom studio "Jury Trap" commentary. | Frontend safely handles nullable tips with clean rule summaries; progressive expert curation via Admin tools in Extended Goals. |

### 中文口頭講稿與原理理解（應對老師 Q&A 重點）

這頁最能展現工程成熟度，建議主動講出 4 個技術風險以及你們已經想好的解方：
1. **PDF 版面百百種**：我們不硬做容易亂猜的黑盒辨識，而是偵測不到週次時明確透過 `warnings[]` 提醒學生手動拉刻度條，或者乾脆略過 PDF 手動設定。
2. **國考原本有缺圖題與繁雜手算題**：我們在 720 題審查階段就主動篩掉 61 題真缺圖題與 9 題手算題，確保學生手機或網頁刷題時不會碰到「題目說如圖卻沒有圖」的壞體驗。
3. **階段題庫太少會不會提早看完、全部變成通識？**（我們昨天才精算過的亮點！）：在我們跨科擴充法規關鍵字與把開挖基礎移到 `S2_Grid` 後，4 個階段的法規題都已超過 14 天用量；即使較少的 `S1` 構造（11 題）看過一輪，引擎也只會**重置該池機率進入重抽複習（軟衰減不為零）**，絕對不會提早變成無關的通識題。
4. **剛匯入的 650 題還沒有老師手寫的評圖警語**：前端已做空值防呆保護（沒資料時安全顯示預設引導語，不會畫面壞掉），未來再透過教師端工具逐步補充。
