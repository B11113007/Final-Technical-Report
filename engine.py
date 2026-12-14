import json
import random
from typing import Callable
from sqlalchemy.orm import Session
from models import Project, Question, UserQuestionHistory

PHASES = ["S1_Site", "S2_Grid", "S3_Plan", "S4_Detail"]

TIER_WEIGHTS = {
    "A_核心必推": 2.0,
    "B_一般可用": 1.0,
    "C1_冷門行政": 0.35,
}


def get_phase_for_week(week: int, total_weeks: int = 8) -> str:
    """Proportionally map any studio week (1..total_weeks, 4/8/16w) to S1..S4."""
    clamped_total = max(1, total_weeks or 8)
    clamped_week = min(max(1, week or 1), clamped_total)
    idx = min(3, ((clamped_week - 1) * 4) // clamped_total)
    return PHASES[idx]


def _load_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _load_json_dict(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _typology_matches(question: Question, allowed_typologies: set[str]) -> bool:
    q_types = set(_load_json_list(question.typologies))
    return bool(q_types & allowed_typologies)


def _material_matches(q_mat: str | None, proj_mat: str | None) -> bool:
    """Check whether question structural material matches student's selected structural material."""
    if not proj_mat:
        return False
    norm_proj = proj_mat.strip().upper()
    if norm_proj == "ALL":
        return False
    proj_canonical = {"RC": "RC", "STEEL": "Steel", "WOOD": "Wood", "SRC": "SRC"}.get(norm_proj, norm_proj)
    q_mats = {m.strip() for m in (q_mat or "ALL").split(",") if m.strip()}
    if proj_canonical == "SRC":
        return bool(q_mats & {"RC", "Steel"})
    return proj_canonical in q_mats


def _has_prior_phase(question: Question, current_phase: str) -> bool:
    if current_phase not in PHASES:
        return False
    curr_idx = PHASES.index(current_phase)
    prior_phases = set(PHASES[:curr_idx])
    q_phases = set(_load_json_list(question.phases))
    return bool(q_phases & prior_phases)


def _load_user_history_map(
    db: Session,
    user_id: str | None,
    project_id: str,
) -> dict[str, UserQuestionHistory]:
    if not user_id:
        return {}
    rows = (
        db.query(UserQuestionHistory)
        .filter(
            UserQuestionHistory.user_id == user_id,
            UserQuestionHistory.project_id == project_id,
        )
        .all()
    )
    return {row.question_id: row for row in rows}


def _pick_weighted_question(
    db: Session,
    candidates: list[Question],
    user_id: str | None,
    project_id: str,
    history_map: dict[str, UserQuestionHistory],
    boost_fn: Callable[[Question], float] | None = None,
) -> Question | None:
    """Pick 1 question using tier weight * priority boost * non-zero anti-repetition soft decay."""
    if not candidates:
        return None

    # Per-pool cycle reset: if user has seen every item in this pool, reset cycle_seen to 0
    if user_id:
        unseen_exists = any(
            (q.id not in history_map) or (history_map[q.id].cycle_seen == 0)
            for q in candidates
        )
        if not unseen_exists:
            cand_ids = {q.id for q in candidates}
            for qid in cand_ids:
                if qid in history_map:
                    history_map[qid].cycle_seen = 0
            (
                db.query(UserQuestionHistory)
                .filter(
                    UserQuestionHistory.user_id == user_id,
                    UserQuestionHistory.project_id == project_id,
                    UserQuestionHistory.question_id.in_(cand_ids),
                )
                .update({"cycle_seen": 0}, synchronize_session=False)
            )
            db.commit()

    weights: list[float] = []
    for q in candidates:
        base_w = TIER_WEIGHTS.get(q.tier or "B_一般可用", 1.0)
        boost_w = boost_fn(q) if boost_fn else 1.0
        hist = history_map.get(q.id)
        if hist is None or hist.cycle_seen == 0:
            decay_w = 1.0
        elif hist.wrong_count > hist.correct_count:
            decay_w = 0.60
        else:
            decay_w = 0.15 ** max(1, hist.cycle_seen)
        weights.append(max(1e-4, base_w * boost_w * decay_w))

    return random.choices(candidates, weights=weights, k=1)[0]


def _pick_first_weighted_tier(
    db: Session,
    tiers: list[tuple[list[Question], Callable[[Question], float] | None]],
    user_id: str | None,
    project_id: str,
    history_map: dict[str, UserQuestionHistory],
) -> Question | None:
    """Select from the first non-empty pool tier using soft decay and priority weights."""
    for pool, boost_fn in tiers:
        if pool:
            return _pick_weighted_question(
                db=db,
                candidates=pool,
                user_id=user_id,
                project_id=project_id,
                history_map=history_map,
                boost_fn=boost_fn,
            )
    return None


def _serialize_question(question: Question, quest_role: str) -> dict:
    options_dict = _load_json_dict(question.options)
    option_keys = ["A", "B", "C", "D"]
    options_list = [options_dict.get(k, "") for k in option_keys if k in options_dict]
    correct_index = option_keys.index(question.answer) if question.answer in option_keys else 0
    components_list = _load_json_list(question.components)
    primary_component = components_list[0] if components_list else question.subject
    phases_list = _load_json_list(question.phases)

    if quest_role == "Bonus_Prior_Review":
        slot_type = "prior_review"
    elif quest_role == "Slot_3_MEP_Context" and question.fatality_level.startswith("高"):
        slot_type = "fatal_trap"
    elif quest_role == "Slot_5_Practical_Trivia":
        slot_type = "practical_trivia"
    else:
        slot_type = "current_phase"

    tip_text = question.design_tip or ""
    return {
        "id": question.id,
        "quest_role": quest_role,
        "slot_role": question.slot_role,
        "slot_type": slot_type,
        "slot_label": question.slot_role,
        "subject": question.subject,
        "phase": phases_list[0] if phases_list else "S3_Plan",
        "typologies": _load_json_list(question.typologies),
        "structural_material": question.structural_material or "ALL",
        "component": primary_component,
        "stem": question.stem,
        "options": options_dict,
        "options_list": options_list,
        "answer": question.answer,
        "correct_index": correct_index,
        "fatality_level": question.fatality_level,
        "law_code_ref": question.law_code_ref,
        "law_reference": question.law_code_ref,
        "design_tip": tip_text,
        "design_tip_error": f"⚠️ 評圖警語：{tip_text}" if tip_text else "",
        "design_tip_correct": f"💡 設計重點：{tip_text}" if tip_text else "",
    }


def assemble_daily_quest(
    db: Session,
    project: Project,
    week: int,
    override_features: dict | None = None,
    override_typology: str | None = None,
    user_id: str | None = None,
    override_material: str | None = None,
    exclude_ids: set[str] | None = None,
) -> dict:
    """Assemble a disciplined 5-Slot (+Bonus) daily quest with v2 multi-phase & priority rules."""
    total_weeks = max(1, project.total_weeks or 8)
    phase = get_phase_for_week(week, total_weeks)

    if override_typology:
        clean_typ = override_typology.strip().upper().replace("-", "")
        specific_typologies = {clean_typ} - {"ALL", ""}
        allowed_typologies = {clean_typ, "ALL"}
    else:
        specific_typologies = {project.typology_primary, project.typology_secondary} - {None, "", "ALL"}
        allowed_typologies = specific_typologies | {"ALL"}

    active_material = override_material or project.structural_material or "ALL"
    project_features = (
        override_features if override_features is not None else _load_json_dict(project.features)
    )
    active_features = {k for k, v in project_features.items() if v}

    all_questions = db.query(Question).all()
    history_map = _load_user_history_map(db, user_id, project.id)

    excluded_set = set(exclude_ids or set())
    selected_ids: set[str] = set()
    quest_questions: list[dict] = []

    def unused(pool: list[Question]) -> list[Question]:
        fresh = [q for q in pool if q.id not in selected_ids and q.id not in excluded_set]
        return fresh or [q for q in pool if q.id not in selected_ids]

    def by_subject(subj: str) -> list[Question]:
        fresh = [q for q in all_questions if q.id not in selected_ids and q.id not in excluded_set and q.subject == subj]
        return fresh or [q for q in all_questions if q.id not in selected_ids and q.subject == subj]

    trivia_all = [q for q in all_questions if "General_Trivia" in _load_json_list(q.phases)]

    # Slot 1: Building Regulation (嚴格對應建築類組優先 + 當期設計階段；空池才回退通識)
    s1_all = [q for q in by_subject("營建法規與實務") if _typology_matches(q, allowed_typologies)]
    s1_phase = [q for q in s1_all if phase in _load_json_list(q.phases)]
    s1_any_phase = [
        q for q in by_subject("營建法規與實務") if phase in _load_json_list(q.phases)
    ]

    def law_boost(q: Question) -> float:
        q_typos = set(_load_json_list(q.typologies)) - {"ALL"}
        return 5.0 if (q_typos & specific_typologies) else 1.0

    slot1_q = _pick_first_weighted_tier(
        db,
        [
            (s1_phase, law_boost),
            (s1_any_phase, law_boost),
            (s1_all, law_boost),
            (unused(trivia_all), None),
        ],
        user_id,
        project.id,
        history_map,
    )
    if slot1_q:
        selected_ids.add(slot1_q.id)
        quest_questions.append(_serialize_question(slot1_q, "Slot_1_Law_Focus"))

    # Slot 2: Building Construction (當期階段 + 結構材料優先)
    s2_all = by_subject("建築構造與施工")
    s2_phase = [q for q in s2_all if phase in _load_json_list(q.phases)]

    def mat_boost(q: Question) -> float:
        return 4.0 if _material_matches(q.structural_material, active_material) else 1.0

    slot2_q = _pick_first_weighted_tier(
        db,
        [
            (s2_phase, mat_boost),
            (s2_all, mat_boost),
            (unused(trivia_all), None),
        ],
        user_id,
        project.id,
        history_map,
    )
    if slot2_q:
        selected_ids.add(slot2_q.id)
        quest_questions.append(_serialize_question(slot2_q, "Slot_2_Construction_Focus"))

    # Slot 3: Environmental Control (當期階段或空間特徵優先 -> 全週通識池)
    s3_all = by_subject("建築環境控制")
    s3_phase_or_feat = [
        q
        for q in s3_all
        if phase in _load_json_list(q.phases) or (q.feature_trigger in active_features)
    ]
    s3_univ = [q for q in s3_all if "Universal_Pool" in _load_json_list(q.phases)]

    def ec_boost(q: Question) -> float:
        return 3.0 if q.feature_trigger in active_features else 1.0

    slot3_q = _pick_first_weighted_tier(
        db,
        [
            (s3_phase_or_feat, ec_boost),
            (s3_univ, ec_boost),
            (s3_all, ec_boost),
            (unused(trivia_all), None),
        ],
        user_id,
        project.id,
        history_map,
    )
    if slot3_q:
        selected_ids.add(slot3_q.id)
        quest_questions.append(_serialize_question(slot3_q, "Slot_3_MEP_Context"))

    # Slot 4: Structural Systems & Intuition (當期階段 -> 結構全週通識池；結構材料優先)
    s4_all = by_subject("建築結構")
    s4_phase = [q for q in s4_all if phase in _load_json_list(q.phases)]
    s4_univ = [q for q in s4_all if "Universal_Pool" in _load_json_list(q.phases)]

    slot4_q = _pick_first_weighted_tier(
        db,
        [
            (s4_phase, mat_boost),
            (s4_univ, mat_boost),
            (s4_all, mat_boost),
            (unused(trivia_all), None),
        ],
        user_id,
        project.id,
        history_map,
    )
    if slot4_q:
        selected_ids.add(slot4_q.id)
        quest_questions.append(_serialize_question(slot4_q, "Slot_4_Structure_Intuition"))

    # Slot 5: Practical Field Trivia
    slot5_q = _pick_first_weighted_tier(
        db,
        [(unused(trivia_all), None)],
        user_id,
        project.id,
        history_map,
    )
    if slot5_q:
        selected_ids.add(slot5_q.id)
        quest_questions.append(_serialize_question(slot5_q, "Slot_5_Practical_Trivia"))

    # Bonus Slot: Prior Phase Review or High-Fatality Blindspot Trap
    bonus_candidates = [q for q in all_questions if q.id not in selected_ids and q.is_active == 1]
    prior_pool = [
        q
        for q in bonus_candidates
        if _has_prior_phase(q, phase) and "Universal_Pool" not in _load_json_list(q.phases)
    ]
    bonus_q = _pick_first_weighted_tier(
        db,
        [
            ([q for q in prior_pool if q.fatality_level.startswith("高")], None),
            (prior_pool, None),
            ([q for q in bonus_candidates if q.fatality_level.startswith("高")], None),
            (bonus_candidates, None),
        ],
        user_id,
        project.id,
        history_map,
    )
    bonus_payload = _serialize_question(bonus_q, "Bonus_Prior_Review") if bonus_q else None

    return {
        "status": "success",
        "project_id": project.id,
        "title": project.title,
        "week": week,
        "phase": phase,
        "total_questions": len(quest_questions),
        "questions": quest_questions,
        "bonus_question": bonus_payload,
    }
