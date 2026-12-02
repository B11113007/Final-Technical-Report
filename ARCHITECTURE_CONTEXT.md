# StudioQuest Backend Architecture & Recommendation Engine Spec (V2)

## 1. Project Background & System Roles
StudioQuest bridges architecture studio design projects with licensing exam subjects via a Duolingo-style daily 5+1 micro-learning quest.
- **Backend Role**: FastAPI, SQLite (`studioquest.db`), SQLAlchemy, Seed Importer, Multi-Slot Recommendation Engine.
- **Frontend Partner**: UI/UX, streak counter, answering modals, design tip cards.

## 2. Updated Domain Taxonomy & Slot Logic
The daily quest does NOT use naive random sampling. It follows a disciplined 5+1 slot model:

1. **Slot 1: Building Regulation (營建法規·當週主力)**
   - Strict typology filtering: Must match `[project.typology_primary, project.typology_secondary, "ALL"]`.
   - Strictly phased to the current week's drawing task (e.g., W1 solar shadows, W4 fire compartments/egress, W5 accessibility).
2. **Slot 2: Building Construction (建築構造·當週主力)**
   - Tied to drawing components of the current week (e.g., W1 diaphragm walls, W3 column grids, W6 Low-E glass/shading, W7 moment joints).
3. **Slot 3: Structural Intuition (建築結構·通識直覺)**
   - Randomly drawn from the qualitative structural intuition pool (stiffness center vs mass center, short column shear, span-to-depth ratios).
4. **Slot 4: Environmental Control (建築環控·情境特徵)**
   - Decoupled from studio weeks. Triggered by project feature flags (`has_basement_parking` -> water tank sizing; `has_atrium` -> dome acoustic focus). Fallback to general daylight/ventilation.
5. **Slot 5: Prior Phase Review OR Blindspot Trap (跨週複習/致命地雷)**
   - Pulls 1 high-fatality question from prior weeks to prevent floor plan revisions from breaking earlier site or zoning limits.
6. **Bonus Slot: Practical Field Trivia (實務冷知識加分, Optional/Bonus)**
   - Drawn randomly from `is_active = 0` questions (procurement laws, license renewal, field pull-off tests, oven-dry timber tests).

## 3. Database Schema (SQLite: `studioquest.db`)

### Table: `projects`
- `id` (TEXT, PK): e.g., "ntust_coliving_01"
- `title` (TEXT): "中山青年共享公寓設計"
- `typology_primary` (TEXT): "H2"
- `typology_secondary` (TEXT): "B4"
- `current_week` (INTEGER): 1 to 8
- `total_weeks` (INTEGER): 8
- `features` (TEXT, JSON string): 
  `{"has_mezzanine": true, "has_basement_parking": true, "has_atrium": true, "has_mep_plant_rooms": true, "requires_barrier_free_units": true}`

### Table: `questions`
- `id` (TEXT, PK): e.g., "110-BL-23"
- `subject` (TEXT): "營建法規與實務", "建築構造與施工", "建築結構", "建築環境控制"
- `year` (INTEGER): 110
- `question_num` (INTEGER): 23
- `stem` (TEXT): Question description and choices
- `options` (TEXT, JSON string): `{"A": "...", "B": "...", "C": "...", "D": "..."}`
- `answer` (TEXT): Correct option letter
- `typologies` (TEXT, JSON string array): `["ALL", "H2", "B4"]`
- `phases` (TEXT, JSON string array): `["S1_Site", "S2_Grid", "S3_Plan", "S4_Detail", "Universal_Pool", "Bonus_Trivia"]`
- `target_weeks` (TEXT, JSON string array): e.g., `["W4"]` or `["W1", "W2"]`
- `components` (TEXT, JSON string array): e.g., `["Room_Interior", "Core_Stairs"]`
- `slot_role` (TEXT): e.g., "Slot 1 (法規·當週)", "Slot 3 (結構·通識)", "Bonus (實務冷知識)"
- `feature_trigger` (TEXT, nullable): e.g., "has_atrium", "has_basement_parking"
- `task_type` (TEXT): "空間尺規題", "構造決策題", "結構定性題", "環控機電題", "行政法規題", "施工管理題"
- `is_active` (INTEGER): 1 for Studio quests, 0 for Bonus trivia
- `fatality_level` (TEXT): "高", "中", "低"
- `law_code_ref` (TEXT): Building code or standard reference
- `design_tip` (TEXT): Studio jury warning

## 4. API Contract for Frontend Partner
- **Endpoint**: `POST /api/quest/assemble`
- **Request**:
  ```json
  {
    "project_id": "ntust_coliving_01",
    "week": 4
  }