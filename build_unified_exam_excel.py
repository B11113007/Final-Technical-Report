import re
import unicodedata
from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pdfplumber

from build_ai_labeled_excel import AI_LABELS as LABELS_110

EXAM_DIR = Path(__file__).parent / "建築師考試歷屆試題"
OUTPUT_XLSX = Path(__file__).parent / "Exam_All_Years_Weekly_Classification.xlsx"

YEARS = ["110", "113", "114"]

OPTION_MAP = {
    "\ue18c": "(A)",
    "\ue18d": "(B)",
    "\ue18e": "(C)",
    "\ue18f": "(D)",
}

HEADER_SKIP_PREFIXES = (
    "110年",
    "113年",
    "114年",
    "頁次:",
    "代號:",
    "24類",
    "25類",
    "考試",
    "暨普通",
    "等 別:",
    "類 科:",
    "科 目:",
    "考試時間:",
    "※注意:",
    "\ue129",
    "\ue12a",
    "\ue12b",
)

WEEKLY_STANDARD_V3 = [
    ("W1", "S1_Site", "基地分析、法規與地質", "建蔽/容積、日照陰影、山坡地坡度、地基調查、連續壁、開挖擋土、液化、地盤改良、基地保水、都市微氣候"),
    ("W2", "S1_Site", "概念量體與全區配置", "建築線退縮、騎樓、空地比、室外無障礙通路坡度、戶外透水鋪面、景觀工程、生態規劃、量體形狀係數F"),
    ("W3", "S2_Grid", "結構系統、規模與柱網", "高層建築規模、建物高度/簷高、RC/SS/SRC/預鑄選型、柱斷面、中空/鋼承板、活載重、剪力牆剛心質心、帶狀桁架、隔震、跨深比"),
    ("W4", "S2_Grid", "地下室、停車與核心筒", "停車位/車道/無障礙車位、地下建築物、法定樓梯坡道、架空走廊、地下室止水帶/防水、Epoxy地坪、受水槽、電梯交通量/機道、無梁版地下室"),
    ("W5", "S3_Plan", "各層平面與防火避難", "水平/挑空防火區劃、步行距離、直通樓梯/安全梯、排煙/綜合檢討、防火時效牆柱、防火被覆、耐燃材料分級、滅火器距離、非結構牆軟層/短柱"),
    ("W6", "S3_Plan", "單元、無障礙與室裝", "無障礙廁所/客房/走廊/樓梯扶手/標誌、無窗居室、樓板防音/衝擊音、室內裝修防焰、綠建材比率、輕鋼架天花、衛浴省水給水、室內空品換氣"),
    ("W7", "S4_Detail", "外殼立面、門窗與物理", "外殼平均熱傳透率、節能玻璃、Low-E、外遮陽隔熱、帷幕牆、外牆磁磚/塗料、鋁窗抗風壓、招牌廣告、熱/光/聲環境、採光照度、吸音餘響聚焦、重力通風"),
    ("W8", "S4_Detail", "構造大樣、屋頂與機電", "鋼構剛接/銲接、SRC/RC鋼筋搭接與韌性接頭、木構/磚拱/冷軋型鋼、屋頂防水/綠屋頂、管道間維護、昇降機房、重力給水/中間水槽、避雷、空調冷凍、火警消防、雨水回收"),
]

WEEK_TO_PHASE = {w: ph for w, ph, _, _ in WEEKLY_STANDARD_V3}

# Remap 110 old weeks -> new 2+2+2+2 primary week
OLD_TO_NEW_WEEK_110 = {
    "W1": "W1",
    "W2": "W2",
    "W3": "W3",
    "W4": "W5",
    "W5": "W6",
    "W6": "W7",
    "W7": "W8",
    "W8": "W8",
}

# Specific overrides for 110 questions under the refined 2+2+2+2 taxonomy
OVERRIDES_110 = {
    "110-BL-21": ("W4", "W5"),   # 地下建築物地下通道 -> W4 地下室與核心筒
    "110-BL-28": ("W4", "W5"),   # 架空走廊 -> W4 跨棟核心筒動線
    "110-BL-34": ("W4", "W5"),   # 法定樓梯坡道代替 -> W4 核心筒樓梯
    "110-BL-68": ("W4", "W6"),   # 無障礙昇降機門 -> W4 電梯核心筒
    "110-BL-71": ("W4", "W3"),   # 無障礙停車位 -> W4 地下室停車
    "110-BC-28": ("W2", ""),     # 戶外運動場地 -> W2 景觀配置
    "110-BC-68": ("W4", "W8"),   # Epoxy 地坪 -> W4 停車場/工坊地坪
    "110-ST-28": ("W4", "W3"),   # 短跨梁剪力 -> W4 地下室/短跨梁
    "110-ST-30": ("W4", "W3"),   # 無梁版地下室 -> W4 地下室
    "110-EC-08": ("W4", "W8"),   # 受水槽容量 -> W4 地下室機房
    "110-EC-09": ("W4", "W5"),   # 電梯交通量 -> W4 核心筒電梯
    "110-EC-32": ("W4", "W8"),   # 電梯機道與安全距離 -> W4 核心筒電梯
}

# Rule tables for 113 & 114
BL_ADMIN_RULES = [
    ("Slot 5 (通識題庫)", "C_冷門行政/偏計算", ["都市更新", "危險及老舊", "危老", "國土計畫", "區域計畫", "非都市土地", "國家公園", "耕地", "農地"], "國土/都更/危老/非都土地行政與獎勵程序"),
    ("Slot 5 (通識題庫)", "A_核心必推", ["建築師法", "開業證書", "懲戒", "公會", "執業範圍", "受託業務"], "建築師法開業與執業核心法規"),
    ("Slot 5 (通識題庫)", "B_一般可用", ["政府採購法", "採購", "最有利標", "同等品", "技術服務", "競圖", "評選委員會"], "政府採購與技術服務招標通識"),
    ("Slot 5 (通識題庫)", "B_一般可用", ["公寓大廈", "管委會", "管理委員會", "區分所有權人", "公共基金", "管理負責人"], "公寓大廈社區管理與移交規範"),
    ("Slot 5 (通識題庫)", "B_一般可用", ["營造業法", "專任工程人員", "工地主任", "優良營造業", "綜合營造業", "專業營造業"], "營造業施工管理與人員資格"),
    ("Slot 5 (通識題庫)", "A_核心必推", ["建造執照", "使用執照", "雜項執照", "拆除執照", "修建", "改建", "增建", "變更使用", "室內裝修管理辦法", "室內裝修業", "施工勘驗", "部分使用執照", "違章建築", "建築法規定,申請", "建築執照"], "建築執照申請、變更與室內裝修管理程序"),
    ("Slot 5 (通識題庫)", "B_一般可用", ["公共安全檢查", "耐震能力評估", "簽證內容不實", "罰鍰", "罰金", "有期徒刑", "強制拆除", "圍籬", "水土保持", "山坡地開發", "工程合約", "住宅性能評估", "簽名及蓋章"], "公安申報、工地安全、山坡地程序與罰則"),
]

BL_WEEK_RULES = [
    ("W4", "W5", "A_核心必推", ["停車", "車位", "車道", "裝卸", "地下建築物", "昇降機", "電梯", "架空走廊", "坡道代替", "樓梯寬度"], "地下室停車、車道與垂直核心筒規範"),
    ("W5", "W4", "A_核心必推", ["防火區劃", "挑空", "步行距離", "直通樓梯", "安全梯", "特別安全梯", "避難層", "出入口", "排煙", "防火避難", "防火門", "防火捲門", "走廊寬度"], "平面避難動線、防火區劃與逃生安全規範"),
    ("W6", "W5", "A_核心必推", ["無障礙", "行動不便", "輪椅", "無窗戶居室", "居室", "樓板衝擊音", "分戶牆", "隔音", "防音", "室內裝修應遵守", "廁所", "客房"], "單元平面、無障礙設施與防音室裝規範"),
    ("W1", "W2", "A_核心必推", ["建蔽率", "容積率", "日照", "陰影", "平均坡度", "法定空地", "容積移轉", "山坡地建築", "地基調查", "高層建築物", "山坡地"], "基地開發強度、日照陰影與坡地管制"),
    ("W2", "W1", "B_一般可用", ["建築線", "騎樓", "無遮簷人行道", "退縮", "空地比", "室外通路", "基地與建築線"], "建築線退縮、騎樓與全區開放空間配置"),
    ("W3", "W4", "B_一般可用", ["建築物高度", "簷高", "防火構造", "構造編", "鋼構造", "木構造", "高層建築"], "建築物規模高度與構造防火分類"),
    ("W7", "W8", "B_一般可用", ["熱傳透率", "外殼", "綠建築", "招牌廣告", "樹立廣告", "採光", "有效通風"], "建築外殼節能與立面附屬構造規範"),
    ("W8", "W7", "B_一般可用", ["雨水", "雜排水", "設備編", "煙囪", "避雷", "給水", "排水", "消防設備", "空調"], "給排水回收與屋頂機電設備規範"),
]

BC_TRIVIA_RULES = [
    ("C_冷門行政/偏計算", ["含水率", "絕乾法", "試體組數", "目標強度", "配比設計", "篩分析", "試驗法", "拉拔試驗", "非破壞性檢測", "放射線檢驗", "衝擊韌性試片"], "材料試驗方法與品管檢驗程序"),
    ("B_一般可用", ["養護", "拌和用水", "坍度", "泵送", "高壓輸送", "滑落孔道", "油氣管", "圍籬", "價值工程", "p.e.r.t", "c.p.m", "要徑", "自主檢查", "監造", "估算", "減排", "蘊含能源", "fsc"], "施工現場管理、工安與工程材料通識"),
    ("B_一般可用", ["膨脹率", "乾縮", "延展性", "變質岩", "花崗", "大理石", "塗料之", "鋁窗之", "鋼材之", "鋼材一般力學", "紅磚之", "合板", "塑合板"], "材料基礎物理性質通識"),
]

BC_WEEK_RULES = [
    ("W1", "W2", "A_核心必推", ["連續壁", "導溝", "開挖", "擋土", "地基調查", "液化", "地盤改良", "基樁", "基礎", "邊坡", "地下探勘", "生態"], "基礎開挖、連續壁與地質災害防範"),
    ("W2", "W1", "B_一般可用", ["透水鋪面", "連鎖磚", "基地保水", "運動場地", "戶外地坪", "室外通路"], "基地景觀鋪面與戶外透水保水構造"),
    ("W3", "W4", "A_核心必推", ["柱斷面", "src", "預鑄", "中空樓板", "鋼承板", "水平勁度", "活載重", "壁式預鑄", "高強度混凝土", "結構系統", "無梁版", "吊車"], "主要結構構造系統與樓板選型"),
    ("W4", "W8", "B_一般可用", ["止水帶", "環氧樹脂", "epoxy", "地下室"], "地下室施工縫止水與停車空間地坪構造"),
    ("W5", "W6", "A_核心必推", ["防火時效", "防火被覆", "防火阻絕", "延燒", "耐燃", "不燃材料", "防焰", "防火門", "高層"], "建築防火構造、耐燃分級與區劃阻絕細節"),
    ("W6", "W5", "A_核心必推", ["綠建材", "無障礙", "輕鋼架", "室內裝修", "衝擊音", "隔音", "地板", "天花板"], "室內裝修、隔音與無障礙細部構造"),
    ("W7", "W8", "A_核心必推", ["low-e", "低輻射", "遮陽", "隔熱", "帷幕牆", "外牆", "磁磚", "面磚", "鋁門窗", "玻璃", "塗料", "開窗"], "外殼立面、帷幕、玻璃與隔熱遮陽構造"),
    ("W8", "W7", "A_核心必推", ["剛接", "開槽銲", "填角銲", "銲接", "螺栓", "鋼筋", "搭接", "保護層", "框組壁", "木構造", "木質", "冷軋", "磚拱", "屋頂", "防水", "綠化屋頂", "管道間", "欄杆", "補強"], "構造細部大樣、屋頂防水與管線維護設計"),
]

EC_WEEK_RULES = [
    ("W1", "W2", "A_核心必推", ["都市氣候", "熱島", "基地保水", "微氣候", "氣候積分", "度日"], "基地微氣候與綠建築基地保水"),
    ("W2", "W1", "B_一般可用", ["形狀係數", "日照", "座向"], "建築量體形狀係數與節能配置"),
    ("W4", "W5", "B_一般可用", ["受水槽", "電梯", "昇降機交通", "機道"], "地下室受水槽與核心筒電梯交通評估"),
    ("W5", "W4", "B_一般可用", ["滅火器", "火災", "排煙"], "平面避難滅火器距離與排煙設計"),
    ("W6", "W5", "B_一般可用", ["綠建材", "大便器", "衛生器具", "室內空氣品質", "甲醛", "換氣"], "單元衛浴器具、綠建材與室內換氣"),
    ("W7", "W8", "A_核心必推", ["low-e", "遮陽", "隔熱", "熱阻", "熱傳透率", "熱橋", "結露", "受潮", "照度", "採光", "日光", "色溫", "眩光", "演色性", "lpd", "吸音", "隔音", "餘響", "音響", "音焦", "通風", "換氣量", "pmv", "熱舒適"], "外殼熱環境、採光照明、聲學與自然通風"),
    ("W8", "W7", "A_核心必推", ["昇降機房", "給水系統", "中間水槽", "減壓閥", "避雷", "火警探測", "滅火設備", "輻射冷暖", "空調", "冰水", "冷媒", "人工濕地", "污水"], "機電設備空間、屋頂給排水、空調與消防系統"),
]

ST_WEEK_RULES = [
    ("W1", "", "A_核心必推", ["土壤液化", "液化潛能", "地質", "基礎"], "基地地質與土壤液化分析"),
    ("W3", "W4", "A_核心必推", ["剪力牆", "剛心", "質心", "帶狀桁架", "隔震", "制振", "二元系統", "活載重", "ss", "rc", "src", "長細比", "偏心斜撐", "梁深", "韌性容量", "抗彎矩構架"], "結構系統選型、剪力牆與柱網載重配置"),
    ("W4", "W3", "A_核心必推", ["無梁版", "穿孔剪力", "短跨", "地下室"], "地下室無梁版與短跨梁剪力檢核"),
    ("W5", "W7", "A_核心必推", ["非結構牆", "短柱", "軟層"], "隔間/窗台非結構牆引發之軟層與短柱效應"),
    ("W8", "W3", "A_核心必推", ["搭接", "塑鉸", "梁柱接頭", "強度減弱型", "箍筋", "壓力鋼筋", "單筋矩形梁"], "結構細部配筋與韌性接頭設計"),
]


def parse_pdf(path: Path, subject: str, code: str, year: str, has_essay: bool, expected: int) -> list[dict]:
    with pdfplumber.open(path) as pdf:
        pages = []
        for p in pdf.pages:
            raw = unicodedata.normalize("NFKC", p.extract_text() or "")
            for k, v in OPTION_MAP.items():
                raw = raw.replace(k, f" {v} ")
            lines = [
                line.strip()
                for line in raw.splitlines()
                if line.strip() and not line.strip().startswith(HEADER_SKIP_PREFIXES)
            ]
            pages.append("\n".join(lines))

    txt = "\n".join(pages)
    if has_essay:
        m = re.search(r"乙、測驗題部分.*", txt)
        if m:
            txt = txt[m.end() :]

    blocks: list[list] = []
    nxt = 1
    for line in txt.splitlines():
        m = re.match(r"^(\d{1,2})\s+(.*)$", line)
        if m and int(m.group(1)) == nxt and nxt <= expected:
            blocks.append([nxt, [m.group(2).strip()]])
            nxt += 1
        elif blocks:
            blocks[-1][1].append(line)

    questions = []
    for qnum, ls in blocks:
        body = "\n".join(ls).strip()
        opt_m = re.search(r"\(A\)\s*(.*?)\s*\(B\)\s*(.*?)\s*\(C\)\s*(.*?)\s*\(D\)\s*(.*)$", body, re.DOTALL)
        if opt_m:
            stem = re.sub(r"\s+", " ", body[: opt_m.start()]).strip()
            opts = [re.sub(r"\s+", " ", opt_m.group(i)).strip() for i in range(1, 5)]
        else:
            stem = re.sub(r"\s+", " ", body).strip()
            opts = ["", "", "", ""]

        questions.append({
            "year": year,
            "id": f"{year}-{code}-{qnum:02d}",
            "subject": subject,
            "qnum": qnum,
            "stem": stem,
            "options": opts,
        })

    assert len(questions) == expected, f"{path.name}: expected {expected}, got {len(questions)}"
    return questions


def detect_typologies(text: str) -> str:
    found = []
    checks = [
        ("H2", ["h-2", "集合住宅", "住宅", "公寓大廈"]),
        ("B4", ["b-4", "旅館", "觀光旅館", "客房"]),
        ("B2", ["商場", "百貨"]),
        ("G2", ["g-2", "辦公", "辦公室"]),
        ("A1", ["戲院", "劇場", "集會堂", "體育館"]),
        ("F1", ["f-1", "醫院", "護理"]),
        ("E", ["教堂", "寺廟", "宗教"]),
    ]
    for code, kws in checks:
        if any(kw in text for kw in kws):
            found.append(code)
    return ", ".join(found) if found else "ALL"


def detect_feature_trigger(text: str) -> str:
    if any(k in text for k in ["無障礙", "行動不便", "輪椅"]):
        return "requires_barrier_free_units"
    if any(k in text for k in ["挑空", "中庭", "吸音", "餘響", "音焦", "穹頂", "重力通風"]):
        return "has_atrium"
    if any(k in text for k in ["地下室", "地下建築物", "連續壁", "擋土", "停車位", "受水槽"]):
        return "has_basement_parking"
    if any(k in text for k in ["機房", "昇降機房", "避雷", "雨水", "雜排水", "火警", "給水", "空調"]):
        return "has_mep_plant_rooms"
    if any(k in text for k in ["夾層"]):
        return "has_mezzanine"
    return "-"


def is_diagram_question(q: dict) -> bool:
    empty_opts = sum(1 for o in q["options"] if not o.strip())
    return empty_opts >= 2 or any(m in q["stem"] for m in ["如圖", "下圖", "上圖", "圖示", "圖中", "所示"])


def is_heavy_calculation(text: str) -> bool:
    return any(
        k in text
        for k in [
            "試問",
            "總計",
            "彎矩為",
            "反力為",
            "靜不定度",
            "零桿",
            "含水率為何",
            "受水槽之容量",
            "顯熱比",
            "最大變形為",
            "降伏強度為",
            "平衡應變狀態",
            "公升",
        ]
    )


def classify_question(q: dict) -> dict:
    qid = q["id"]
    subj = q["subject"]
    full_text = (q["stem"] + " " + " ".join(q["options"])).lower()
    typos = detect_typologies(full_text)
    feat = detect_feature_trigger(full_text)
    diagram = is_diagram_question(q)

    # Carry over and remap 110 verified classifications to 2+2+2+2
    if qid in LABELS_110:
        old_slot, old_weeks, old_typos, old_feat, old_fat, old_usable, reason = LABELS_110[qid]
        if qid in OVERRIDES_110:
            pw, sw = OVERRIDES_110[qid]
        elif old_weeks in ("All_Time", "W1-W8"):
            pw, sw = old_weeks, ""
        else:
            mapped = list(dict.fromkeys(OLD_TO_NEW_WEEK_110[w.strip()] for w in old_weeks.split(",")))
            pw = mapped[0]
            sw = ", ".join(mapped[1:])

        slot_label = old_slot.replace("Slot 4 (結構·通識)", "Slot 4 (結構·通識/優先)")
        if diagram or old_usable == "需補圖":
            tier = "D_需補圖（暫緩）"
        elif old_usable == "偏計算題" or (slot_label.startswith("Slot 5") and old_fat == "低" and any(k in full_text for k in ["國土", "都更", "危老", "非都市", "罰則", "罰鍰"])):
            tier = "C_冷門行政/偏計算"
        elif old_fat == "高" or any(k in full_text for k in ["開業證書", "雜項執照", "無障礙", "防火區劃", "挑空", "連續壁", "遮陽", "low-e"]):
            tier = "A_核心必推"
        else:
            tier = "B_一般可用"

        return {
            "slot_role": slot_label,
            "primary_week": pw,
            "secondary_weeks": sw or "-",
            "phase": "General_Trivia" if pw == "All_Time" else ("Universal_Pool" if pw == "W1-W8" else WEEK_TO_PHASE[pw]),
            "typologies": old_typos,
            "feature_trigger": old_feat or "-",
            "tier": tier,
            "reason": reason,
        }

    # 113 & 114 rules
    if subj == "營建法規與實務":
        for pw, sw, tier_default, kws, reason in BL_WEEK_RULES:
            if any(kw in full_text for kw in kws):
                # Exception: admin procedures mentioning 室內裝修管理辦法/執照 go to Slot 5
                if any(adm in full_text for adm in ["室內裝修管理辦法", "室內裝修業", "領得建造執照後", "雜項執照", "申請建造執照書件"]):
                    break
                tier = "D_需補圖（暫緩）" if diagram else tier_default
                return {
                    "slot_role": "Slot 1 (法規·當週)",
                    "primary_week": pw,
                    "secondary_weeks": sw or "-",
                    "phase": WEEK_TO_PHASE[pw],
                    "typologies": typos,
                    "feature_trigger": feat,
                    "tier": tier,
                    "reason": reason,
                }
        for slot_label, tier_default, kws, reason in BL_ADMIN_RULES:
            if any(kw in full_text for kw in kws):
                return {
                    "slot_role": slot_label,
                    "primary_week": "All_Time",
                    "secondary_weeks": "-",
                    "phase": "General_Trivia",
                    "typologies": typos,
                    "feature_trigger": feat,
                    "tier": "D_需補圖（暫緩）" if diagram else tier_default,
                    "reason": reason,
                }
        return {
            "slot_role": "Slot 5 (通識題庫)",
            "primary_week": "All_Time",
            "secondary_weeks": "-",
            "phase": "General_Trivia",
            "typologies": typos,
            "feature_trigger": feat,
            "tier": "D_需補圖（暫緩）" if diagram else "B_一般可用",
            "reason": "一般法規實務與執業行政通識",
        }

    if subj == "建築構造與施工":
        for tier_default, kws, reason in BC_TRIVIA_RULES:
            if any(kw in full_text for kw in kws):
                tier = "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else tier_default)
                return {
                    "slot_role": "Slot 5 (通識題庫)",
                    "primary_week": "All_Time",
                    "secondary_weeks": "-",
                    "phase": "General_Trivia",
                    "typologies": typos,
                    "feature_trigger": feat,
                    "tier": tier,
                    "reason": reason,
                }
        for pw, sw, tier_default, kws, reason in BC_WEEK_RULES:
            if any(kw in full_text for kw in kws):
                tier = "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else tier_default)
                return {
                    "slot_role": "Slot 2 (構造·當週)",
                    "primary_week": pw,
                    "secondary_weeks": sw or "-",
                    "phase": WEEK_TO_PHASE[pw],
                    "typologies": typos,
                    "feature_trigger": feat,
                    "tier": tier,
                    "reason": reason,
                }
        return {
            "slot_role": "Slot 5 (通識題庫)",
            "primary_week": "All_Time",
            "secondary_weeks": "-",
            "phase": "General_Trivia",
            "typologies": typos,
            "feature_trigger": feat,
            "tier": "D_需補圖（暫緩）" if diagram else "B_一般可用",
            "reason": "施工管理與建築材料通識",
        }

    if subj == "建築環境控制":
        if any(k in full_text for k in ["decipol", "olf", "空氣品質管理法", "室內空氣品質標準"]):
            return {
                "slot_role": "Slot 5 (通識題庫)",
                "primary_week": "All_Time",
                "secondary_weeks": "-",
                "phase": "General_Trivia",
                "typologies": typos,
                "feature_trigger": feat,
                "tier": "D_需補圖（暫緩）" if diagram else "B_一般可用",
                "reason": "環控指標定義與法規數值冷知識",
            }
        for pw, sw, tier_default, kws, reason in EC_WEEK_RULES:
            if any(kw in full_text for kw in kws):
                tier = "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else tier_default)
                return {
                    "slot_role": "Slot 3 (環控·優先/通識)",
                    "primary_week": pw,
                    "secondary_weeks": sw or "-",
                    "phase": WEEK_TO_PHASE[pw],
                    "typologies": typos,
                    "feature_trigger": feat,
                    "tier": tier,
                    "reason": reason,
                }
        return {
            "slot_role": "Slot 3 (環控·優先/通識)",
            "primary_week": "W1-W8",
            "secondary_weeks": "-",
            "phase": "Universal_Pool",
            "typologies": typos,
            "feature_trigger": feat,
            "tier": "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else "B_一般可用"),
            "reason": "建築物理與環控基礎原理（全週通識）",
        }

    # 建築結構
    for pw, sw, tier_default, kws, reason in ST_WEEK_RULES:
        if any(kw in full_text for kw in kws):
            tier = "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else tier_default)
            return {
                "slot_role": "Slot 4 (結構·通識/優先)",
                "primary_week": pw,
                "secondary_weeks": sw or "-",
                "phase": WEEK_TO_PHASE[pw],
                "typologies": typos,
                "feature_trigger": feat,
                "tier": tier,
                "reason": reason,
            }
    tier = "D_需補圖（暫緩）" if diagram else ("C_冷門行政/偏計算" if is_heavy_calculation(full_text) else "B_一般可用")
    return {
        "slot_role": "Slot 4 (結構·通識/優先)",
        "primary_week": "W1-W8",
        "secondary_weeks": "-",
        "phase": "Universal_Pool",
        "typologies": typos,
        "feature_trigger": feat,
        "tier": tier,
        "reason": "結構力學與耐震概念（全週通識）",
    }


def build_unified_excel():
    subjects_cfg = [
        ("營建法規與實務", "營建法規與實務", "BL", False, 80),
        ("建築構造", "建築構造與施工", "BC", False, 80),
        ("建築結構", "建築結構", "ST", True, 40),
        ("環境控制", "建築環境控制", "EC", True, 40),
    ]

    all_by_subject: dict[str, list[dict]] = {cfg[1]: [] for cfg in subjects_cfg}
    year_counts: dict[str, dict[str, int]] = {y: {} for y in YEARS}

    for y in YEARS:
        for file_stem, subj_name, code, has_essay, expected in subjects_cfg:
            pdf_path = EXAM_DIR / f"{y}{file_stem}.pdf"
            qs = parse_pdf(pdf_path, subj_name, code, y, has_essay, expected)
            for q in qs:
                q.update(classify_question(q))
            all_by_subject[subj_name].extend(qs)
            year_counts[y][subj_name] = len(qs)

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "總覽統計"

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(color="FFFFFF", bold=True)
    total_fill = PatternFill("solid", fgColor="E2E8F0")
    total_font = Font(bold=True)
    slot5_fill = PatternFill("solid", fgColor="EFF6FF")
    tier_a_fill = PatternFill("solid", fgColor="DCFCE7")
    tier_c_fill = PatternFill("solid", fgColor="F1F5F9")
    tier_d_fill = PatternFill("solid", fgColor="FEF3C7")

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
        "全週通識(W1-W8)",
        "Slot 5 通識",
        "A_核心必推",
        "B_一般可用",
        "C_冷門/偏計算",
        "D_需補圖",
    ]
    ws_sum.append(sum_headers)
    for cell in ws_sum[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    subj_headers = [
        "年份",
        "題目ID",
        "題號",
        "AI 判定槽位",
        "主歸屬週次 (單選)",
        "延伸週次",
        "設計階段 (Phase)",
        "適用建築類組",
        "空間特徵觸發",
        "推薦等級 (A/B/C/D)",
        "分類依據說明",
        "題幹",
        "選項 A",
        "選項 B",
        "選項 C",
        "選項 D",
        "人工確認 (✅/❌)",
        "人工修改週次/槽位",
        "人工備註",
    ]

    summary_rows = []
    grand = [0] * 15  # Total, W1..W8, Univ, Slot5, A, B, C, D

    for _, subj_name, _, _, _ in subjects_cfg:
        qs = all_by_subject[subj_name]
        ws = wb.create_sheet(subj_name)
        ws.append(subj_headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        wk_counts = [0] * 8
        univ = slot5 = t_a = t_b = t_c = t_d = 0

        for q in qs:
            pw = q["primary_week"]
            if pw == "All_Time":
                slot5 += 1
            elif pw == "W1-W8":
                univ += 1
            else:
                idx = int(pw[1:]) - 1
                wk_counts[idx] += 1

            if q["tier"] == "A_核心必推":
                t_a += 1
            elif q["tier"] == "B_一般可用":
                t_b += 1
            elif q["tier"] == "C_冷門行政/偏計算":
                t_c += 1
            else:
                t_d += 1

            ws.append([
                int(q["year"]),
                q["id"],
                q["qnum"],
                q["slot_role"],
                q["primary_week"],
                q["secondary_weeks"],
                q["phase"],
                q["typologies"],
                q["feature_trigger"],
                q["tier"],
                q["reason"],
                q["stem"],
                q["options"][0],
                q["options"][1],
                q["options"][2],
                q["options"][3],
                "",
                "",
                "",
            ])
            r_idx = ws.max_row
            if q["slot_role"].startswith("Slot 5"):
                ws.cell(row=r_idx, column=4).fill = slot5_fill
            tier_cell = ws.cell(row=r_idx, column=10)
            if q["tier"] == "A_核心必推":
                tier_cell.fill = tier_a_fill
            elif q["tier"] == "C_冷門行政/偏計算":
                tier_cell.fill = tier_c_fill
            elif q["tier"] == "D_需補圖（暫緩）":
                tier_cell.fill = tier_d_fill

        ws.freeze_panes = "D2"

        total_n = len(qs)
        assert sum(wk_counts) + univ + slot5 == total_n
        assert t_a + t_b + t_c + t_d == total_n

        nums = [total_n, *wk_counts, univ, slot5, t_a, t_b, t_c, t_d]
        for i, val in enumerate(nums):
            grand[i] += val
        row_stat = [subj_name, *nums]
        ws_sum.append(row_stat)
        summary_rows.append(row_stat)

    ws_sum.append(["合計 (3年720題)", *grand])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = total_fill
        cell.font = total_font

    # Year x Subject breakdown table in Sheet 1
    ws_sum.append([])
    ws_sum.append(["年份 \\ 科目", "營建法規與實務", "建築構造與施工", "建築結構", "建築環境控制", "年份合計"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = header_fill
        cell.font = header_font
    for y in YEARS:
        yc = year_counts[y]
        row_y = [
            f"{y} 年",
            yc["營建法規與實務"],
            yc["建築構造與施工"],
            yc["建築結構"],
            yc["建築環境控制"],
            sum(yc.values()),
        ]
        ws_sum.append(row_y)

    ws_std = wb.create_sheet("8週分類標準表 (2+2+2+2)")
    ws_std.append(["週次", "設計階段", "當週設計任務", "對應法規 / 構造 / 環控 / 結構主題"])
    for cell in ws_std[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in WEEKLY_STANDARD_V3:
        ws_std.append(list(row))

    for ws in wb.worksheets:
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 10), 46)

    wb.save(OUTPUT_XLSX)
    return summary_rows, grand


if __name__ == "__main__":
    rows, grand = build_unified_excel()
    print(f"Generated {OUTPUT_XLSX.name} (Total={grand[0]} questions, 0 pending)\n")
    for r in rows:
        print(
            f"{r[0]:10s} | Total={r[1]:3d} | W1-W8={r[2:10]} | Univ={r[10]:2d} | Slot5={r[11]:3d} | A={r[12]:3d} B={r[13]:3d} C={r[14]:2d} D={r[15]:2d}"
        )
    print(
        f"{'合計':10s} | Total={grand[0]:3d} | W1-W8={grand[1:9]} | Univ={grand[9]:2d} | Slot5={grand[10]:3d} | A={grand[11]:3d} B={grand[12]:3d} C={grand[13]:2d} D={grand[14]:2d}"
    )
