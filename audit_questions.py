import json
from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from database import SessionLocal
from models import Question

REPORT_PATH = Path(__file__).parent / "Step2_Question_Review_Report.xlsx"

WEEKLY_STANDARD = [
    ("W1", "S1_Site", "基地分析與法規檢討", "日照陰影、建蔽/容積、基地保水、連續壁開挖"),
    ("W2", "S1_Site", "基地配置與量體草圖", "量體退縮、外殼遮陽、地下室開挖介面"),
    ("W3", "S2_Grid", "結構柱網與系統選定", "柱跨距、鋼構斷面、SRC 構造、受水槽/機房配置"),
    ("W4", "S3_Plan", "平面動線與防火區劃", "挑空防火區劃、水平防火區劃、走廊淨寬、電梯交通量"),
    ("W5", "S3_Plan", "無障礙與單元細節", "無障礙廁所/客房尺度、室內通路淨寬"),
    ("W6", "S4_Detail", "外殼立面與物理環境", "Low-E 玻璃、外遮陽隔熱、大廳/穹頂聲學"),
    ("W7", "S4_Detail", "結構/構造細部大樣", "鋼構剛接接頭、SRC 鋼筋淨距"),
    ("W8", "S4_Detail", "屋頂防水與設備機房", "屋頂防水工法、昇降機房規範、給排水蓄水池"),
]

WEEK_TO_EXPECTED_PHASE = {w: phase for w, phase, _, _ in WEEKLY_STANDARD}


def _load_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _check_consistency(q: Question) -> tuple[str, str]:
    """Check whether phases and target_weeks align with the W1-W8 standard."""
    phases = _load_list(q.phases)
    weeks = _load_list(q.target_weeks)

    if q.is_active == 0:
        if "Bonus_Trivia" in phases and "All_Time" in weeks:
            return "正常 (已對調至 Slot 5)", "實務冷知識，不綁定週次"
        return "待確認", f"is_active=0 但 phases={phases}, weeks={weeks}"

    if "Universal_Pool" in phases:
        return "正常 (全週期通識)", "適用 W1-W8（Slot 3 結構通識 / Slot 4 通用環控）"

    expected_phases = {WEEK_TO_EXPECTED_PHASE[w] for w in weeks if w in WEEK_TO_EXPECTED_PHASE}
    if not expected_phases:
        return "⚠️ 缺週次", f"無對應 W1-W8：weeks={weeks}"

    if set(phases) == expected_phases:
        return "正常", "週次與 Phase 一致"

    # Cross-phase questions (e.g., W2, W6 tagged S4_Detail)
    return "⚠️ 跨階段", f"目前 phases={phases}，依週次 {weeks} 應包含 {sorted(expected_phases)}"


def generate_step2_report():
    db = SessionLocal()
    try:
        questions = db.query(Question).order_by(Question.is_active.desc(), Question.slot_role, Question.id).all()
    finally:
        db.close()

    wb = openpyxl.Workbook()

    # --- Sheet 1: 覆蓋率矩陣 ---
    ws_cov = wb.active
    ws_cov.title = "覆蓋率矩陣"

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(color="FFFFFF", bold=True)
    gap_fill = PatternFill("solid", fgColor="FEE2E2")
    gap_font = Font(color="B91C1C", bold=True)
    ok_fill = PatternFill("solid", fgColor="DCFCE7")

    weeks_cols = ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"]
    cov_headers = ["槽位 (Slot Role)", "題數合計"] + weeks_cols + ["全週期/冷知識", "缺口週次"]
    ws_cov.append(cov_headers)
    for cell in ws_cov[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    slot_groups = [
        ("Slot 1 (法規·當週)", lambda q: q.is_active == 1 and q.slot_role.startswith("Slot 1")),
        ("Slot 2 (構造·當週)", lambda q: q.is_active == 1 and q.slot_role.startswith("Slot 2")),
        ("Slot 3 (結構·通識)", lambda q: q.is_active == 1 and q.slot_role.startswith("Slot 3")),
        ("Slot 4 (環控·情境)", lambda q: q.is_active == 1 and q.slot_role.startswith("Slot 4")),
        ("Slot 5 (實務冷知識·原Bonus)", lambda q: q.is_active == 0),
    ]

    coverage_summary = []
    for label, pred in slot_groups:
        group_qs = [q for q in questions if pred(q)]
        week_counts = []
        gaps = []
        for w in weeks_cols:
            cnt = sum(1 for q in group_qs if w in _load_list(q.target_weeks))
            week_counts.append(cnt)
            if cnt == 0 and label.startswith(("Slot 1", "Slot 2")):
                gaps.append(w)
        universal_cnt = sum(
            1
            for q in group_qs
            if "Universal_Pool" in _load_list(q.phases) or "All_Time" in _load_list(q.target_weeks)
        )
        row_vals = [label, len(group_qs)] + week_counts + [universal_cnt, ", ".join(gaps) if gaps else "無"]
        ws_cov.append(row_vals)
        coverage_summary.append((label, len(group_qs), week_counts, gaps))

        row_idx = ws_cov.max_row
        for c_idx in range(3, 11):
            cell = ws_cov.cell(row=row_idx, column=c_idx)
            cell.alignment = Alignment(horizontal="center")
            if cell.value == 0 and label.startswith(("Slot 1", "Slot 2")):
                cell.fill = gap_fill
                cell.font = gap_font
            elif cell.value > 0:
                cell.fill = ok_fill

    ws_cov.append([])
    ws_cov.append(["說明", "Slot 1（法規）與 Slot 2（構造）為強綁定週次槽位，標紅 0 題處即為步驟 3 優先補題缺口。"])

    # --- Sheet 2: 題目逐題審查表 ---
    ws_rev = wb.create_sheet("題目逐題審查表")
    rev_headers = [
        "題目ID",
        "考科",
        "目前槽位 (slot_role)",
        "適用類組 (typologies)",
        "階段 (phases)",
        "週次 (target_weeks)",
        "特徵觸發 (feature_trigger)",
        "致命度",
        "題幹摘要",
        "AI 初判狀態",
        "AI 檢查備註",
        "人工確認 (✅/❌)",
        "建議修改週次 (如 W4)",
        "人工備註",
    ]
    ws_rev.append(rev_headers)
    for cell in ws_rev[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    flagged_rows = []
    for q in questions:
        status, note = _check_consistency(q)
        if status.startswith("⚠️"):
            flagged_rows.append((q.id, q.slot_role, _load_list(q.target_weeks), note))
        ws_rev.append([
            q.id,
            q.subject,
            q.slot_role,
            ", ".join(_load_list(q.typologies)),
            ", ".join(_load_list(q.phases)),
            ", ".join(_load_list(q.target_weeks)),
            q.feature_trigger or "-",
            q.fatality_level,
            q.stem[:120],
            status,
            note,
            "",
            "",
            "",
        ])

    ws_rev.freeze_panes = "B2"

    # --- Sheet 3: 週次分類標準表 ---
    ws_std = wb.create_sheet("週次分類標準表")
    ws_std.append(["週次", "設計階段 (Phase)", "當週設計任務", "對應法規 / 構造 / 環控核心主題"])
    for cell in ws_std[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in WEEKLY_STANDARD:
        ws_std.append(list(row))

    for ws in [ws_cov, ws_rev, ws_std]:
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 4, 12), 48)

    wb.save(REPORT_PATH)
    return len(questions), coverage_summary, flagged_rows


if __name__ == "__main__":
    total, cov, flagged = generate_step2_report()
    print(f"Generated {REPORT_PATH.name} ({total} questions audited).\n")
    print("=== 覆蓋率矩陣 (W1..W8) ===")
    for label, cnt, wks, gaps in cov:
        print(f"{label:24s} | Total={cnt:2d} | W1-W8={wks} | Gaps={gaps or 'None'}")
    print("\n=== AI 初判異常 / 跨階段題目 ===")
    for qid, role, wks, note in flagged:
        print(f"- {qid} ({role}, weeks={wks}): {note}")
