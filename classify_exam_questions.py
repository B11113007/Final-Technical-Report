import re
import unicodedata
from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pdfplumber

EXAM_DIR = Path(__file__).parent / "建築師考試歷屆試題"
OUTPUT_XLSX = Path(__file__).parent / "Exam_110_Weekly_Classification.xlsx"

OPTION_MAP = {
    "\ue18c": "(A)",
    "\ue18d": "(B)",
    "\ue18e": "(C)",
    "\ue18f": "(D)",
}

WEEKLY_STANDARD = [
    ("W1", "S1_Site", "基地分析與法規檢討", "日照陰影、建蔽/容積、基地保水、連續壁、土壤液化、地質"),
    ("W2", "S1_Site", "基地配置與量體草圖", "退縮建築、面前道路、騎樓、基地綠化、外殼節能"),
    ("W3", "S2_Grid", "結構柱網與系統選定", "柱斷面、H型鋼、SRC、剪力牆、活載重、受水槽、地下停車"),
    ("W4", "S3_Plan", "平面動線與防火區劃", "防火區劃、挑空、步行距離、直通樓梯、安全梯、走廊、電梯"),
    ("W5", "S3_Plan", "無障礙與單元細節", "無障礙、輪椅、坡道、廁所扶手、客房、居室尺度"),
    ("W6", "S4_Detail", "外殼立面與物理環境", "Low-E玻璃、遮陽、隔熱、帷幕牆、採光、聲學、通風、熱舒適"),
    ("W7", "S4_Detail", "結構/構造細部大樣", "剛接、銲接、螺栓、鋼筋搭接、保護層、箍筋、模板、混凝土"),
    ("W8", "S4_Detail", "屋頂防水與設備機房", "屋頂防水、昇降機房、空調主機、給排水、消防、避雷、發電機"),
]

WEEK_TO_PHASE = {w: ph for w, ph, _, _ in WEEKLY_STANDARD}

TRIVIA_KEYWORDS = [
    "採購", "招標", "同等品", "建築師法", "開業證書", "懲戒", "公會", "罰鍰", "罰則",
    "室內裝修管理辦法", "營造業法", "品管", "自主檢查", "監造計畫", "查驗", "拉拔試驗",
    "烘箱絕乾法", "含水率", "滑落孔道", "圍籬", "執照", "使用執照", "雜項執照",
    "拆除執照", "公共安全檢查", "申報辦法", "建築師業務", "水土保持", "山坡地",
    "都市更新", "危老", "契約", "估驗", "驗收", "decipol", "olf",
]

WEEK_KEYWORD_RULES = [
    ("W1", ["日照", "陰影", "容積率", "建蔽率", "基地保水", "透水鋪面", "連續壁", "擋土", "開挖", "土壤液化", "地下水位", "地質", "基礎", "樁", "地盤"]),
    ("W2", ["面前道路", "建築線", "退縮", "騎樓", "無遮簷人行道", "院落", "綠化", "基地面積"]),
    ("W3", ["柱斷面", "h型鋼", "箱型柱", "src", "剪力牆", "二元系統", "活載重", "靜載重", "受水槽", "地下室", "停車位", "車道", "坡道"]),
    ("W4", ["防火區劃", "挑空", "步行距離", "直通樓梯", "安全梯", "特別安全梯", "排煙", "走廊", "出入口", "防火門", "防火捲門", "電梯", "昇降機", "交通量"]),
    ("W5", ["無障礙", "行動不便", "輪椅", "扶手", "馬桶", "廁所", "盥洗室", "迴轉", "客房", "居室", "樓梯級高", "級深"]),
    ("W6", ["low-e", "遮陽", "隔熱", "帷幕牆", "外牆", "採光", "照度", "晝光", "聲學", "吸音", "隔音", "迴音", "殘響", "聲聚焦", "通風", "換氣", "熱舒適", "pmv", "結露", "熱傳"]),
    ("W7", ["剛接", "鉸接", "開槽銲", "銲接", "螺栓", "鋼筋", "搭接", "錨定", "保護層", "箍筋", "模板", "澆置", "坍度", "養護", "磚拱", "石材", "面磚", "塗裝", "木構造"]),
    ("W8", ["屋頂防水", "防水", "昇降機房", "機房", "空調", "冰水主機", "冷卻水塔", "給水", "排水", "污水", "化糞池", "消防", "撒水", "避雷", "緊急供電", "發電機"]),
]

EXAM_FILES = [
    ("110營建法規與實務.pdf", "營建法規與實務", "BL", False, 80),
    ("110建築構造.pdf", "建築構造與施工", "BC", False, 80),
    ("110建築結構.pdf", "建築結構", "ST", True, 40),
    ("110環境控制.pdf", "建築環境控制", "EC", True, 40),
]


def _clean_exam_text(pdf_path: Path, has_essay_section: bool) -> str:
    with pdfplumber.open(pdf_path) as pdf:
        pages = []
        for page in pdf.pages:
            raw = unicodedata.normalize("NFKC", page.extract_text() or "")
            for pua, label in OPTION_MAP.items():
                raw = raw.replace(pua, f" {label} ")
            # Remove MOEX page headers
            lines = []
            for line in raw.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith(("110年專門職業", "頁次:", "代號:", "24類科技師", "考試分階段", "考試暨普通", "等 別:", "類 科:", "科 目:", "考試時間:", "※注意:", "", "", "")):
                    continue
                lines.append(stripped)
            pages.append("\n".join(lines))

    full_text = "\n".join(pages)
    if has_essay_section:
        marker = re.search(r"乙、測驗題部分.*", full_text)
        if marker:
            full_text = full_text[marker.end() :]
    return full_text


def parse_questions_from_pdf(
    pdf_path: Path, subject: str, code: str, has_essay: bool, expected_count: int
) -> list[dict]:
    text = _clean_exam_text(pdf_path, has_essay)
    # Only split on sequential question numbers 1..expected_count at line start
    raw_lines = text.splitlines()
    blocks: list[tuple[int, list[str]]] = []
    next_q = 1
    for line in raw_lines:
        m = re.match(r"^(\d{1,2})\s+(.*)$", line)
        if m and int(m.group(1)) == next_q and next_q <= expected_count:
            blocks.append((next_q, [m.group(2).strip()]))
            next_q += 1
        elif blocks:
            blocks[-1][1].append(line)

    questions = []
    for qnum, lines in blocks:
        body = "\n".join(lines).strip()
        opt_match = re.search(
            r"\(A\)\s*(.*?)\s*\(B\)\s*(.*?)\s*\(C\)\s*(.*?)\s*\(D\)\s*(.*)$",
            body,
            re.DOTALL,
        )
        if opt_match:
            stem = re.sub(r"\s+", " ", body[: opt_match.start()]).strip()
            opts = [re.sub(r"\s+", " ", opt_match.group(i)).strip() for i in range(1, 5)]
        else:
            stem = re.sub(r"\s+", " ", body).strip()
            opts = ["", "", "", ""]

        questions.append({
            "id": f"110-{code}-{qnum:02d}",
            "subject": subject,
            "qnum": qnum,
            "stem": stem,
            "options": opts,
        })
    return questions


def classify_question(q: dict) -> dict:
    subject = q["subject"]
    full_text = (q["stem"] + " " + " ".join(q["options"])).lower()
    has_diagram = any(m in q["stem"] for m in ["如圖", "下圖", "所示"])

    # 1. Check Trivia / Administrative / Lab testing (Slot 5)
    for kw in TRIVIA_KEYWORDS:
        if kw in full_text:
            return {
                "slot_role": "Slot 5 (實務冷知識)",
                "weeks": "All_Time",
                "phase": "Bonus_Trivia",
                "matched_kw": kw,
                "has_diagram": "是" if has_diagram else "否",
            }

    # 2. Subject-specific slot & weekly classification
    if subject == "建築結構":
        return {
            "slot_role": "Slot 3 (結構·通識)",
            "weeks": "W1-W8",
            "phase": "Universal_Pool",
            "matched_kw": "結構定性/力學通識",
            "has_diagram": "是" if has_diagram else "否",
        }

    matched_weeks = []
    matched_kws = []
    for week, kws in WEEK_KEYWORD_RULES:
        hits = [kw for kw in kws if kw in full_text]
        if hits:
            matched_weeks.append(week)
            matched_kws.extend(hits[:2])

    if subject == "營建法規與實務":
        slot_role = "Slot 1 (法規·當週)"
    elif subject == "建築構造與施工":
        slot_role = "Slot 2 (構造·當週)"
    else:
        slot_role = "Slot 4 (環控·情境)"

    if not matched_weeks:
        if subject == "建築環境控制":
            return {
                "slot_role": slot_role,
                "weeks": "W1-W8",
                "phase": "Universal_Pool",
                "matched_kw": "通用環控原理",
                "has_diagram": "是" if has_diagram else "否",
            }
        return {
            "slot_role": slot_role,
            "weeks": "待分類",
            "phase": "待確認",
            "matched_kw": "未命中預設關鍵字",
            "has_diagram": "是" if has_diagram else "否",
        }

    phases = sorted({WEEK_TO_PHASE[w] for w in matched_weeks})
    return {
        "slot_role": slot_role,
        "weeks": ", ".join(matched_weeks),
        "phase": ", ".join(phases),
        "matched_kw": ", ".join(dict.fromkeys(matched_kws)),
        "has_diagram": "是" if has_diagram else "否",
    }


def build_excel():
    all_by_subject: dict[str, list[dict]] = {}
    for fname, subject, code, has_essay, expected_cnt in EXAM_FILES:
        qs = parse_questions_from_pdf(EXAM_DIR / fname, subject, code, has_essay, expected_cnt)
        for q in qs:
            q.update(classify_question(q))
        all_by_subject[subject] = qs

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "總覽統計"

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(color="FFFFFF", bold=True)
    warn_fill = PatternFill("solid", fgColor="FEF3C7")

    sum_headers = [
        "科目",
        "總題數",
        "W1",
        "W2",
        "W3",
        "W4",
        "W5",
        "W6",
        "W7",
        "W8",
        "W1-W8(通識)",
        "All_Time(冷知識)",
        "待分類",
        "含圖表題數",
    ]
    ws_sum.append(sum_headers)
    for cell in ws_sum[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    summary_rows = []
    for subject, qs in all_by_subject.items():
        wk_cols = [sum(1 for q in qs if f"W{i}" in q["weeks"].split(", ")) for i in range(1, 9)]
        univ = sum(1 for q in qs if q["weeks"] == "W1-W8")
        trivia = sum(1 for q in qs if q["weeks"] == "All_Time")
        pending = sum(1 for q in qs if q["weeks"] == "待分類")
        diag = sum(1 for q in qs if q["has_diagram"] == "是")
        row = [subject, len(qs)] + wk_cols + [univ, trivia, pending, diag]
        ws_sum.append(row)
        summary_rows.append(row)

    # Subject sheets (按科目區分)
    subj_headers = [
        "題目ID",
        "題號",
        "建議槽位",
        "建議週次",
        "設計階段 (Phase)",
        "AI 分類關鍵字",
        "含圖表",
        "題幹",
        "選項 A",
        "選項 B",
        "選項 C",
        "選項 D",
        "人工確認 (✅/❌)",
        "人工修改週次",
        "備註",
    ]
    for subject, qs in all_by_subject.items():
        ws = wb.create_sheet(subject)
        ws.append(subj_headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for q in qs:
            ws.append([
                q["id"],
                q["qnum"],
                q["slot_role"],
                q["weeks"],
                q["phase"],
                q["matched_kw"],
                q["has_diagram"],
                q["stem"],
                q["options"][0],
                q["options"][1],
                q["options"][2],
                q["options"][3],
                "",
                "",
                "",
            ])
            if q["weeks"] == "待分類":
                ws.cell(row=ws.max_row, column=4).fill = warn_fill
        ws.freeze_panes = "C2"

    # Weekly standard reference sheet
    ws_std = wb.create_sheet("週次分類標準表")
    ws_std.append(["週次", "設計階段", "當週任務", "對應主題"])
    for cell in ws_std[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in WEEKLY_STANDARD:
        ws_std.append(list(row))

    for ws in wb.worksheets:
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 10), 46)

    wb.save(OUTPUT_XLSX)
    return summary_rows


if __name__ == "__main__":
    rows = build_excel()
    print(f"Generated {OUTPUT_XLSX.name}\n")
    for r in rows:
        print(
            f"{r[0]:10s} | Total={r[1]:2d} | W1-W8={r[2:10]} | Univ={r[10]:2d} | Trivia={r[11]:2d} | Pending={r[12]:2d} | Diagram={r[13]:2d}"
        )
