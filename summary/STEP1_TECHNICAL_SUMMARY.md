# StudioQuest Technical Summary — Step 1：統一專案設定與 PDF 解析架構

> [!NOTE]
> 本文件整理步驟 1（後端專案設定標準化、真實 PDF 題目單解析、動態週次自動推進）的技術設計、實作成果與後續待辦（步驟 2–4），可直接作為技術報告素材。

---

## 1. 核心設計目標：Single Source of Truth（單一資料標準）

無論使用者透過 **「上傳 PDF 題目單」** 或 **「手動填寫設定」** 建立專案，後端皆強制使用同一份 Pydantic Schema（`ProjectProfileBase` / `ProjectFeatures`），確保兩條路徑產出的資料結構、欄位型別與預設值 100% 一致。

### 統一專案設定欄位（`schemas.py`）

| 欄位 | 型別 | 預設值 | 說明 |
|---|---|---|---|
| `title` | `str` | 必填 | 專案名稱（例：中山青年共享公寓設計） |
| `country` | `str` | `"TW"` | 法規所屬國家/區域，保留未來跨國擴充彈性 |
| `typology_primary` | `str` | 必填 | 主要建築類型（自動正規化如 `H-2` → `H2`） |
| `typology_secondary` | `str \| null` | `null` | 次要複合用途（選填，PDF 有抓到才帶入） |
| `total_weeks` | `int (1–8)` | `8` | 設計總週數（PDF 無週次表時預設 8，可手調） |
| `current_week` | `int (1–8)` | `1` | 目前進度週次 |
| `features` | `ProjectFeatures` | 全 `false` | 5 個空間特徵布林旗標（絕不為 `null`） |

#### 5 個空間特徵布林旗標（`ProjectFeatures`）
- `has_mezzanine`（夾層 / Loft / 複層）
- `has_basement_parking`（地下室 / 地下停車）
- `has_atrium`（挑空 / 中庭 / 挑高大廳）
- `has_mep_plant_rooms`（台電/電信/發電機/消防/水箱機房）
- `requires_barrier_free_units`（無障礙 / 行動不便者單元）

---

## 2. 真實 PDF 解析架構與盲點防護（`syllabus_parser.py`）

以兩份真實課程題目單（`112-2 中山青年共享公寓設計.pdf` 與 `113設計題目一.pdf`）進行驗證，實作以下機制解決實務解析盲點：

```mermaid
flowchart LR
    A["上傳 PDF"] --> B["pdfplumber 擷取文字 + NFKC 正規化"]
    B --> C["關鍵字計分判斷 Typology"]
    B --> D["進度表 Regex 偵測 Total Weeks"]
    B --> E["同義詞 + 否定語境視窗偵測 Features"]
    C & D & E --> F["輸出 ProjectProfile 草稿 + Warnings"]
    F --> G["前端確認/微調"]
    G --> H["POST /api/projects 正式存檔"]
```

### 解決的 4 個關鍵盲點
1. **Unicode 相容字元問題**：實測發現 `113設計題目一.pdf` 中的「行動不便者」被擷取為相容字元（`行動不便者`），導致關鍵字比對失敗。解析前先執行 `unicodedata.normalize("NFKC", text)`，徹底消除字元編碼差異。
2. **複合用途排序誤判**：以**關鍵字命中次數加權排序**取代固定順序，避免次要附屬空間（如宗教建築中選配的「長短期神職人員住宿空間」）蓋過主體用途（`D2` 集會堂）。
3. **同義詞與否定/弱限定語境**：命中特徵關鍵字時檢查前後 18 字視窗；若出現 `僅須標示`、`不設`、`無需`、`免設` 等詞彙（例如 PDF 2 的「停車需求：僅須標示進出車道」），保守設為 `false` 並於 `warnings` 提示使用者手動確認。
4. **無進度表 PDF 的容錯**：若 PDF 未包含明確週次表（如 `113設計題目一.pdf`），`has_explicit_schedule` 回傳 `false`、`total_weeks` 預設 `8` 並附帶警告訊息。

---

## 3. Duolingo 式動態週次自動計算（`main.py`）

為解決靜態 PDF 無法反映「學生目前進行到第幾週」的問題，在 `projects` 資料表新增 `start_week` 與 `start_date`：

- **自動推進公式（`compute_effective_week`）**：
  $$\text{effective\_week} = \min\left(\text{total\_weeks},\ \text{start\_week} + \left\lfloor \frac{\text{today} - \text{start\_date}}{7\text{ 天}} \right\rfloor\right)$$
- **彈性手動調整**：使用者透過 `PATCH /api/projects/{project_id}` 調整 `current_week`（1–8）時，後端同步將 `start_week` 設為該週、重設 `start_date = today`，之後仍維持每 7 天自動推進。

---

## 4. 新增／更新的後端檔案與端點

| 檔案 / 端點 | 職責 |
|---|---|
| `schemas.py` | 統一 `ProjectFeatures`、`ProjectProfileBase`、`SyllabusParseResponse`、`ProjectOut` |
| `syllabus_parser.py` | `pdfplumber` 文字擷取、NFKC 正規化、語境視窗特徵抽取 |
| `database.py` / `models.py` | 新增 `country`、`start_week`、`start_date` 欄位與 SQLite 安全遷移 |
| `POST /api/syllabus/parse` | 解析上傳 PDF 並回傳統一格式的草稿與 `warnings` |
| `POST /api/projects` | 手動建立專案或確認儲存 PDF 草稿 |
| `GET /api/projects/{id}` | 取得專案資料與即時計算的 `effective_week` |
| `PATCH /api/projects/{id}` | 手動調整週次（1–8）、總週數、類型或空間特徵 |
| `POST /api/quest/assemble` | 支援 `effective_week` 自動代入，並讓傳入的 `typology` 與 `feature_flags` 實際生效 |

---

## 5. 驗證結果

- **`test_step1_profile.py`**：通過兩份真實 PDF 解析測試、手動建立專案預設值驗證、動態週次推進（+7 天 / +35 天上限鎖定）與 `PATCH` 手動覆寫測試。
- **`test_quest.py`**：原有 5-Slot 出題、Week 1–8 全週次覆蓋與前端相容端點測試全數通過。

---

## 6. 後續步驟（Roadmap）

- **步驟 2**：建立「週次 → 設計任務 → 對應主題」分類標準表，產出題庫覆蓋率報表並匯出 Excel 供人工快速檢查週次標籤。
- **步驟 3**：依覆蓋率缺口匯入更多題目（含格式檢核與重複排除）。
- **步驟 3.5**：新增作答紀錄資料表，將 `/api/quest/submit` 結果持久化。
- **步驟 4**：實作每日題數調整選項與基於作答紀錄的個人化推送邏輯。
