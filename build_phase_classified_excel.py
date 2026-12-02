import re
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from pathlib import Path
import pdfplumber

from build_unified_exam_excel import (
    BC_TRIVIA_RULES,
    BL_ADMIN_RULES,
    EXAM_DIR,
    LABELS_110,
    OLD_TO_NEW_WEEK_110,
    OVERRIDES_110,
    WEEK_TO_PHASE,
    YEARS,
    detect_feature_trigger,
    is_diagram_question,
    parse_pdf,
)

OUTPUT_XLSX = Path(__file__).parent / "Exam_All_Years_Phase_Classification.xlsx"
ANS_DIR = Path(__file__).parent / "建築師考試歷屆試題答案"

SUBJECTS_CFG = [
    ("營建法規與實務", "營建法規與實務", "BL", False, 80),
    ("建築構造", "建築構造與施工", "BC", False, 80),
    ("建築結構", "建築結構", "ST", True, 40),
    ("環境控制", "建築環境控制", "EC", True, 40),
]

RESCUED_NON_DIAGRAM_IDS = {
    "110-BC-06",
    "110-BC-32",
    "110-BC-52",
    "110-ST-01",
    "110-ST-39",
    "113-BC-13",
    "114-BC-09",
    "114-BC-73",
    "114-ST-03",
}

EXCAVATION_TO_S2_110_IDS = {
    "110-BC-17",
    "110-BC-18",
    "110-BC-34",
    "110-BC-38",
    "110-BC-60",
    "110-BC-65",
}

PHASE_ORDER = [
    "S1_Site",
    "S2_Grid",
    "S3_Plan",
    "S4_Detail",
    "Universal_Pool",
    "General_Trivia",
]

PHASE_WEEK_LABEL = {
    "S1_Site": "W1-W2",
    "S2_Grid": "W3-W4",
    "S3_Plan": "W5-W6",
    "S4_Detail": "W7-W8",
    "Universal_Pool": "W1-W8",
    "General_Trivia": "All_Time",
}

PHASE_STANDARDS_TABLE = [
    ("S1_Site", "基地分析、法規與地質量體", "W1", "W1-W2", "W1-W4", "建蔽/容積、日照陰影、山坡地、建築線退縮、地基調查/液化、農舍/使用分區、透水保水、都市微氣候"),
    ("S2_Grid", "結構系統、地下室與核心筒", "W2", "W3-W4", "W5-W8", "地下室開挖/連續壁/擋土/基樁/基礎、RC/SS/SRC/木構/預鑄選型、剪力牆剛心質心、活載重、耐風、防空避難、停車位/車道、無梁版、止水帶、受水槽/電梯"),
    ("S3_Plan", "各層平面、防火避難與無障礙", "W3", "W5-W6", "W9-W12", "水平/挑空防火區劃、步行距離/安全梯、無障礙廁所/客房/走廊、無窗居室、採光開口、附屬空間、防音/室裝綠建材"),
    ("S4_Detail", "外殼立面、物理與構造大樣機電", "W4", "W7-W8", "W13-W16", "Low-E/遮陽/帷幕/磁磚、熱光聲物理、鋼構剛接/銲接/鋼筋搭接、木構防蟻/低碳評估、屋頂防水、給排水/空調/消防/避雷"),
    ("Universal_Pool", "全週通識池（結構/環控）", "W1-W4", "W1-W8", "W1-W16", "結構力學/耐震定性原理、建築物理熱傳基礎；若當週有相關優先題則優先推送，其餘隨機抽取"),
    ("General_Trivia", "Slot 5 通識冷知識池", "All_Time", "All_Time", "All_Time", "不綁定設計階段的法規行政/執照/採購/都更、構造材料試驗/品管/工安、環控數值定義（C1低權重放入）"),
]

# v2 phase rules (excavation/continuous wall/retaining/foundation moved to S2_Grid)
BL_PHASE_RULES_V2 = [
    ("S1_Site", "A_核心必推", ["建蔽率", "容積率", "日照", "陰影", "平均坡度", "法定空地", "容積移轉", "山坡地建築", "地基調查", "建築線", "騎樓", "無遮簷人行道", "退縮", "空地比", "室外通路", "基地與建築線", "農業用地", "農舍", "違規使用", "使用分區"], "基地開發強度、日照坡地、用地分區與建築線退縮"),
    ("S2_Grid", "A_核心必推", ["停車", "車位", "車道", "裝卸", "地下建築物", "昇降機", "電梯", "架空走廊", "坡道代替", "樓梯寬度", "建築物高度", "簷高", "高層建築", "挖土", "開挖", "擋土", "連續壁", "基礎", "基樁", "防空避難", "耐風", "構造編", "鋼構造", "木構造"], "建築規模高度、地下室開挖/停車、核心筒與結構耐風規範"),
    ("S3_Plan", "A_核心必推", ["防火區劃", "挑空", "步行距離", "直通樓梯", "安全梯", "特別安全梯", "避難層", "出入口", "排煙", "防火避難", "防火門", "防火捲門", "走廊寬度", "無障礙", "行動不便", "輪椅", "無窗戶居室", "居室", "樓板衝擊音", "分戶牆", "隔音", "防音", "室內裝修應遵守", "廁所", "客房", "採光", "開口", "附屬空間", "防火構造"], "平面避難防火區劃、無障礙單元、採光開口與附屬空間規範"),
    ("S4_Detail", "B_一般可用", ["熱傳透率", "外殼", "綠建築", "綠建材", "裝修材料", "樓地板面材料", "招牌廣告", "樹立廣告", "有效通風", "雨水", "雜排水", "設備編", "煙囪", "避雷", "給水", "排水", "消防設備", "空調", "防火構造", "遮陽", "隔熱"], "外殼節能、綠建材裝修比例、立面附屬構造與設備規範"),
]

BC_PHASE_RULES_V2 = [
    ("S1_Site", "A_核心必推", ["地基調查", "地下探勘", "土壤液化", "液化", "地盤改良", "邊坡", "透水鋪面", "連鎖磚", "基地保水", "生態", "運動場地", "戶外地坪", "室外通路", "景觀"], "基地地質調查、液化改良與戶外透水景觀構造"),
    ("S2_Grid", "A_核心必推", ["連續壁", "導溝", "開挖", "擋土", "基樁", "樁基礎", "基礎", "筏式基礎", "地下室", "止水帶", "環氧樹脂", "epoxy", "柱斷面", "src", "預鑄", "中空樓板", "鋼承板", "水平勁度", "活載重", "壁式預鑄", "高強度混凝土", "結構系統", "無梁版", "吊車", "鋁合金模板", "模板", "鋼結構", "鋼構造", "結構用鋼材", "箱形鋼柱", "箱形 鋼柱", "木結構", "高性能混凝土", "混凝土材料"], "基礎開挖/連續壁/擋土、地下室與主結構系統構造"),
    ("S3_Plan", "A_核心必推", ["防火時效", "防火被覆", "防火阻絕", "延燒", "耐燃", "不燃材料", "防焰", "防火門", "無障礙", "輕鋼架", "室內裝修", "衝擊音", "隔音", "吸音", "地板", "天花板", "綠建材", "整體衛浴", "防火工法", "加強磚牆"], "防火區劃、室內裝修、隔音與無障礙構造"),
    ("S4_Detail", "A_核心必推", ["low-e", "低輻射", "遮陽", "隔熱", "帷幕牆", "外牆", "磁磚", "面磚", "壁磚", "鋁門窗", "玻璃", "塗料", "開窗", "剛接", "開槽銲", "填角銲", "銲接", "螺栓", "鋼筋", "搭接", "保護層", "框組壁", "木構造", "木質", "防蟻", "白蟻", "冷軋", "磚拱", "屋頂", "防水", "綠化屋頂", "管道間", "欄杆", "補強", "低碳建築", "lebr", "接合節點", "接合設計", "柱梁接合", "紅磚砌築", "溫室氣體"], "外殼立面帷幕、構造大樣接頭、屋頂防水與建材評定"),
]

BC_TRIVIA_RULES_V2 = list(BC_TRIVIA_RULES) + [
    ("C_冷門行政/偏計算", ["非破壞檢測"], "材料試驗方法與非破壞檢測程序"),
    ("B_一般可用", ["6063-t5", "金屬材料", "拆除構造物", "分工結構圖", "進度安排", "成本會計", "建築資訊模型", "bim"], "工程管理、BIM、拆除作業與金屬材料通識"),
]

BL_ADMIN_RULES_V2 = list(BL_ADMIN_RULES) + [
    ("Slot 5 (通識題庫)", "C_冷門行政", ["都市計畫定期通盤檢討"], "都市計畫定期通盤檢討行政程序"),
]

EC_PHASE_RULES_V2 = [
    ("S1_Site", "A_核心必推", ["都市氣候", "熱島", "基地保水", "微氣候", "氣候積分", "度日"], "基地微氣候與綠建築基地保水"),
    ("S1_Site", "B_一般可用", ["形狀係數", "日照", "座向"], "建築量體形狀係數與節能配置"),
    ("S2_Grid", "B_一般可用", ["受水槽", "電梯", "昇降機交通", "機道"], "地下室受水槽與核心筒電梯交通評估"),
    ("S3_Plan", "B_一般可用", ["滅火器", "火災", "排煙", "綠建材", "大便器", "衛生器具", "室內空氣品質", "甲醛", "換氣"], "平面避難滅火排煙、衛浴器具與室內換氣"),
    ("S4_Detail", "A_核心必推", ["low-e", "遮陽", "隔熱", "熱阻", "熱傳透率", "熱橋", "結露", "受潮", "照度", "採光", "日光", "色溫", "眩光", "演色性", "lpd", "吸音", "隔音", "餘響", "音響", "音焦", "通風", "換氣量", "pmv", "熱舒適", "昇降機房", "給水系統", "中間水槽", "減壓閥", "避雷", "火警探測", "滅火設備", "輻射冷暖", "空調", "冰水", "冷媒", "人工濕地", "污水"], "外殼熱光聲環境、天然採光通風與屋頂機電空調系統"),
]

ST_PHASE_RULES_V2 = [
    ("S1_Site", "A_核心必推", ["土壤液化", "液化潛能", "地質"], "基地地質與土壤液化分析"),
    ("S2_Grid", "A_核心必推", ["基礎", "擋土牆", "基樁", "剪力牆", "剛心", "質心", "帶狀桁架", "隔震", "制振", "二元系統", "活載重", "長細比", "偏心斜撐", "梁深", "韌性容量", "抗彎矩構架", "無梁版", "穿孔剪力", "短跨", "地下室"], "基礎/擋土、結構系統選型、剪力牆與柱網載重配置"),
    ("S3_Plan", "A_核心必推", ["非結構牆", "短柱", "軟層"], "隔間/窗台非結構牆引發之軟層與短柱效應"),
    ("S4_Detail", "A_核心必推", ["搭接", "塑鉸", "梁柱接頭", "強度減弱型", "箍筋", "壓力鋼筋", "單筋矩形梁"], "結構細部配筋與韌性接頭設計"),
]

STRONG_ADMIN_STATUTE_KWS = [
    "建築師法",
    "政府採購法",
    "營造業法",
    "公寓大廈",
    "都市更新",
    "國土計畫",
    "區域計畫",
    "危險及老舊",
    "住宅法",
    "文化資產保存法",
    "中央法規標準法",
    "違章建築",
    "室內裝修管理辦法",
    "室內裝修業",
    "領得建造執照後",
    "雜項執照",
    "申請建造執照書件",
    "都市計畫定期通盤檢討",
]

TYPOLOGY_CHECKS_V2 = [
    ("A1", ["a-1", "戲院", "劇場", "電影院", "音樂廳", "演講廳", "集會堂", "體育館", "觀眾席", "表演廳"]),
    ("A2", ["a-2", "車站", "候船室", "航空站"]),
    ("B1", ["b-1", "歌廳", "舞廳", "夜總會", "視聽歌唱"]),
    ("B2", ["b-2", "商場", "百貨", "量販店", "零售市場", "超級市場", "市場"]),
    ("B3", ["b-3", "餐廳", "飲食店", "咖啡廳", "食堂"]),
    ("B4", ["b-4", "旅館", "觀光旅館", "飯店", "民宿", "客房"]),
    ("C1, C2", ["c-1", "c-2", "工廠", "廠房", "作業廠房", "倉庫"]),
    ("D1", ["d-1", "健身房", "游泳池", "保齡球館", "運動場"]),
    ("D2", ["d-2", "博物館", "美術館", "圖書館", "展示場", "展覽館", "會議廳"]),
    ("D3, D4", ["d-3", "d-4", "學校", "教室", "大學", "小學", "中學", "校舍", "補習班"]),
    ("E", ["教堂", "寺廟", "宗教", "宗祠"]),
    ("F1", ["f-1", "醫院", "療養院", "醫療"]),
    ("F2", ["f-2", "身心障礙", "社會福利"]),
    ("F3", ["f-3", "幼兒園", "幼稚園", "托嬰", "托兒所"]),
    ("G1", ["g-1", "銀行", "金融", "證券"]),
    ("G2", ["g-2", "辦公廳", "辦公室", "辦公大樓", "政府機關", "事務所"]),
    ("G3", ["g-3", "店鋪", "零售商店", "診所"]),
    ("H1", ["h-1", "宿舍", "養老院", "護理之家", "老人福利", "安養"]),
    ("H2", ["h-2", "集合住宅", "住宅", "公寓大廈", "農舍"]),
]

# All 58 manual review annotations from user's reviewed Excel
USER_REVIEW_OVERRIDES: dict[str, dict] = {
    # Law (BL) - confirmed Slot 5
    **{
        qid: {
            "phases": ["General_Trivia"],
            "slot_role": "Slot 5 (通識題庫)",
            "note": "人工確認維持 Slot 5 通識題庫",
        }
        for qid in [
            "113-BL-08", "113-BL-19", "113-BL-32", "113-BL-35", "113-BL-39",
            "113-BL-40", "113-BL-41", "113-BL-42", "113-BL-61", "113-BL-73",
            "113-BL-75", "113-BL-76", "113-BL-77", "114-BL-05", "114-BL-06",
        ]
    },
    # Law (BL) - specific phase/typology overrides
    "113-BL-80": {"phases": ["S1_Site"], "slot_role": "Slot 1 (法規·當週)", "note": "人工確認：農舍用地審查屬基地階段 S1_Site"},
    "113-BL-27": {"phases": ["S3_Plan", "S4_Detail"], "slot_role": "Slot 1 (法規·當週)", "typologies": "A1", "note": "人工確認：防火構造屬平面與細部複合階段"},
    "113-BL-34": {"phases": ["S3_Plan"], "slot_role": "Slot 1 (法規·當週)", "note": "人工確認：無障礙設施歸入 S3_Plan"},
    "114-BL-70": {"phases": ["S3_Plan"], "slot_role": "Slot 1 (法規·當週)", "note": "人工確認：無障礙設施歸入 S3_Plan"},
    "114-BL-22": {"phases": ["S3_Plan"], "slot_role": "Slot 1 (法規·當週)", "note": "人工確認：採光開口檢討歸入 S3_Plan"},
    "114-BL-28": {"phases": ["S2_Grid", "S3_Plan"], "slot_role": "Slot 1 (法規·當週)", "typologies": "D3, D4", "note": "人工確認：學校防空避難優先推給學校類組"},
    "114-BL-35": {"phases": ["S3_Plan"], "slot_role": "Slot 1 (法規·當週)", "typologies": "C1, C2", "note": "人工確認：廠房附屬空間優先推給工廠類組"},
    "114-BL-37": {"phases": ["S4_Detail"], "slot_role": "Slot 1 (法規·當週)", "note": "人工確認：室內裝修綠建材比例歸入 S4_Detail"},

    # Construction (BC) - foundation/grid overrides
    **{
        qid: {"phases": ["S2_Grid"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：基礎設計/載重歸入 S2_Grid"}
        for qid in ["113-BC-18", "113-BC-20", "114-BC-46", "114-BC-63"]
    },
    "113-BC-27": {"phases": ["S2_Grid", "S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "materials": "Wood", "note": "人工確認：木構造基礎與構架橫跨 S2_Grid 與 S4_Detail"},
    "113-BC-67": {"phases": ["S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "materials": "Wood", "note": "人工確認：木構造白蟻防治歸入 S4_Detail"},
    "114-BC-17": {"phases": ["S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：鋪面綠建材標章歸入 S4_Detail"},
    "114-BC-72": {"phases": ["S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：低碳建築評估 LEBR 歸入 S4_Detail"},
    **{
        qid: {"phases": ["S2_Grid"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：結構本體相關歸入 S2_Grid"}
        for qid in ["113-BC-21", "113-BC-22", "113-BC-47", "113-BC-55", "114-BC-02", "114-BC-28", "114-BC-55"]
    },
    "114-BC-58": {"phases": ["S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：帷幕牆歸入 S4_Detail"},
    **{
        qid: {"phases": ["S3_Plan", "S4_Detail"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：維持 S3_Plan 與 S4_Detail 多重角色"}
        for qid in ["113-BC-16", "113-BC-17", "113-BC-66", "114-BC-15"]
    },
    "113-BC-45": {"phases": ["S3_Plan", "S4_Detail", "General_Trivia"], "slot_role": "Slot 2 (構造·當週) / Slot 5 (通識)", "note": "人工確認：維持室內鋪面多重角色"},
    **{
        qid: {"phases": ["S2_Grid"], "slot_role": "Slot 2 (構造·當週)", "note": "人工確認：結構材料/構造本體歸入 S2_Grid"}
        for qid in ["113-BC-06", "113-BC-11", "113-BC-12", "113-BC-36", "114-BC-12"]
    },
    **{
        qid: {"phases": ["S4_Detail", "General_Trivia"], "slot_role": "Slot 2 (構造·當週) / Slot 5 (通識)", "note": "人工確認：維持細部與材料通識多重角色"}
        for qid in ["113-BC-70", "114-BC-29", "114-BC-39", "114-BC-64"]
    },

    # MEP (EC)
    "114-EC-12": {"phases": ["S1_Site"], "slot_role": "Slot 3 (環控·優先/通識)", "note": "人工確認：採光基準涉及基地條件歸入 S1_Site"},
    "114-EC-25": {"phases": ["S3_Plan"], "slot_role": "Slot 3 (環控·優先/通識)", "note": "人工確認：室內消防空間配置歸入 S3_Plan"},
    "114-EC-28": {"phases": ["S3_Plan"], "slot_role": "Slot 3 (環控·優先/通識)", "note": "人工確認：室內開窗對流通風歸入 S3_Plan"},

    # Structure (ST)
    "113-ST-10": {"phases": ["Universal_Pool"], "slot_role": "Slot 4 (結構·通識/優先)", "note": "人工確認：梁上柱耐震觀念歸入結構通識池"},
    "114-ST-33": {"phases": ["Universal_Pool"], "slot_role": "Slot 4 (結構·通識/優先)", "note": "人工確認：偏心斜撐觀念歸入結構通識池"},
    "114-ST-30": {"phases": ["S3_Plan"], "slot_role": "Slot 4 (結構·通識/優先)", "materials": "RC", "note": "人工確認：RC 柱配筋與平面關係歸入 S3_Plan"},
}


def detect_typologies_v2(stem: str, options: list[str]) -> str:
    """Detect applicable Taiwan 24-class building typologies, preferring stem matches."""
    stem_l = stem.lower()
    full_l = (stem + " " + " ".join(options)).lower()

    def _scan(text: str) -> list[str]:
        found: list[str] = []
        for code_str, kws in TYPOLOGY_CHECKS_V2:
            if any(kw in text for kw in kws):
                for c in code_str.split(","):
                    code = c.strip()
                    if code and code not in found:
                        found.append(code)
        return found

    hits = _scan(stem_l)
    if not hits:
        hits = _scan(full_l)
    return ", ".join(hits) if hits else "ALL"


def detect_structural_materials(stem: str, options: list[str], subject: str) -> str:
    """Tag structural material priority: Wood, Steel, RC, combinations, or ALL."""
    if subject == "建築環境控制":
        return "ALL"

    full_text = (stem + " " + " ".join(options)).lower()

    if subject == "營建法規與實務":
        mats: list[str] = []
        if any(k in full_text for k in ["木構造", "木造"]):
            mats.append("Wood")
        if any(k in full_text for k in ["鋼構造", "鋼骨", "鋼骨鋼筋混凝土", "src"]):
            mats.append("Steel")
        if any(k in full_text for k in ["鋼筋混凝土", "rc造", "鋼骨鋼筋混凝土", "src"]):
            mats.append("RC")
        # Order consistently: Wood, Steel, RC
        ordered = [m for m in ("Wood", "Steel", "RC") if m in mats]
        return ", ".join(ordered) if ordered else "ALL"

    # Construction & Structure
    wood_kws = [
        "木構造", "木結構", "木造", "木質", "集成材", "框組壁", "2 × 4", "2×4",
        "木材", "clt", "直交集成板", "合板", "防蟻", "白蟻", "工程木材",
        "赤松", "柳杉", "木構件", "原木",
    ]
    steel_kws = [
        "鋼構造", "鋼骨", "型鋼", "h型鋼", "箱型鋼", "箱形鋼柱", "箱形 鋼柱", "鋼柱",
        "鋼承板", "高強度螺栓", "高拉力螺栓", "銲接", "焊道", "銲道", "開槽銲", "填角銲",
        "偏心斜撐", "同心斜撐", "冷軋", "鋼板樁", "鋼材", "強度減弱型", "rbs",
        "ss造", "鋼結構", "src", "鋼構",
    ]
    rc_kws = [
        "鋼筋混凝土", "rc造", "src", "預力混凝土", "預鑄混凝土",
        "高強度混凝土", "混凝土", "鋼筋", "箍筋", "繫筋", "搭接",
        "保護層", "單筋矩形梁", "平衡鋼筋比", "無梁版", "水灰比",
        "坍度", "水泥", "骨材", "拌和", "澆置", "模板", "pc樁",
        "rc樁", "筏式基礎", "連續壁",
    ]

    found: list[str] = []
    if any(k in full_text for k in wood_kws):
        found.append("Wood")
    if any(k in full_text for k in steel_kws):
        found.append("Steel")
    if any(k in full_text for k in rc_kws):
        found.append("RC")
    return ", ".join(found) if found else "ALL"


def is_heavy_calculation_v2(full_text: str) -> bool:
    """Identify true formula/numeric calculation items without false-positiving conceptual questions."""
    return any(
        k in full_text
        for k in [
            "彎矩為",
            "反力為",
            "靜不定度",
            "零桿",
            "含水率為何",
            "受水槽之容量",
            "顯熱比",
            "最大變形為",
            "降伏強度為",
            "單筋矩形梁",
            "沙賓",
            "美國冷凍噸",
            "a =20",
            "總計為",
            "最接近多少秒",
            "大約相當於多少",
        ]
    )


def _score_phase_rules(full_text: str, phase_rules: list, weight: int = 2) -> dict[str, tuple[int, str, str]]:
    """Score each phase based on keyword hits across rules."""
    scores: dict[str, list] = {}
    for phase, tier_def, kws, reason in phase_rules:
        hits = sum(1 for kw in kws if kw in full_text)
        if hits > 0:
            if phase not in scores:
                scores[phase] = [0, tier_def, reason]
            scores[phase][0] += hits * weight
    return {ph: (val[0], val[1], val[2]) for ph, val in scores.items()}


def _finalize_tier_and_action(
    tier_base: str,
    diagram: bool,
    heavy_calc: bool,
    qid: str,
) -> tuple[str, str]:
    """Map base tier + flags into final 5-level tier and import recommendation."""
    if diagram and qid not in RESCUED_NON_DIAGRAM_IDS:
        return "D_真缺圖", "跳過 (skip - 需補圖)"
    if heavy_calc or tier_base == "C_偏計算":
        return "C2_偏繁雜手算", "跳過 (skip - 手算題)"
    if tier_base in ("C_冷門行政", "C_冷門行政/偏計算"):
        return "C1_冷門行政", "匯入 Slot 5 (低權重)"
    if tier_base == "A_核心必推":
        return "A_核心必推", "匯入主庫 (優先推送)"
    return "B_一般可用", "匯入主庫 (標準推送)"


def _order_phases(phases: list[str]) -> list[str]:
    unique = []
    for p in PHASE_ORDER:
        if p in phases and p not in unique:
            unique.append(p)
    return unique


def _slot_role_for_phases(base_slot: str, phases: list[str]) -> str:
    has_trivia = "General_Trivia" in phases
    has_design = any(p in ("S1_Site", "S2_Grid", "S3_Plan", "S4_Detail", "Universal_Pool") for p in phases)
    if has_trivia and has_design:
        return f"{base_slot} / Slot 5 (通識)"
    if has_trivia:
        return "Slot 5 (通識題庫)"
    return base_slot


def _select_multi_phases(candidates: list[tuple[int, str, str, str, str]]) -> tuple[list[str], str, str, str]:
    """Pick primary and tied/near-tied phases (top_sc - 1) without flagging multi-phase as conflict."""
    candidates.sort(key=lambda x: x[0], reverse=True)
    top_sc = candidates[0][0]
    chosen = [c for c in candidates if c[0] >= top_sc - 1][:3]
    phases = _order_phases([c[1] for c in chosen])
    tier_base = "A_核心必推" if any(c[3] == "A_核心必推" for c in chosen) else chosen[0][3]
    reason = "；".join(dict.fromkeys(c[4] for c in chosen))
    return phases, tier_base, reason, (" / ".join(phases) if len(phases) > 1 else "-")


def classify_question_phase(q: dict) -> dict:
    qid = q["id"]
    subj = q["subject"]
    full_text = (q["stem"] + " " + " ".join(q["options"])).lower()
    typos = detect_typologies_v2(q["stem"], q["options"])
    feat = detect_feature_trigger(full_text)
    mats = detect_structural_materials(q["stem"], q["options"], subj)
    diagram = is_diagram_question(q) and qid not in RESCUED_NON_DIAGRAM_IDS
    heavy_calc = is_heavy_calculation_v2(full_text)

    # 1. Reuse and remap verified 110 classifications
    if qid in LABELS_110:
        old_slot, old_weeks, old_typos, old_feat, old_fat, old_usable, reason = LABELS_110[qid]
        if qid in EXCAVATION_TO_S2_110_IDS:
            phase = "S2_Grid"
            reason = f"{reason}（地下室開挖/基礎統一調整至 S2_Grid）"
        elif qid in OVERRIDES_110:
            pw = OVERRIDES_110[qid][0]
            phase = WEEK_TO_PHASE[pw]
        elif old_weeks == "All_Time":
            phase = "General_Trivia"
        elif old_weeks == "W1-W8":
            phase = "Universal_Pool"
        else:
            first_w = OLD_TO_NEW_WEEK_110[old_weeks.split(",")[0].strip()]
            phase = WEEK_TO_PHASE[first_w]

        phases = [phase]
        slot_role = old_slot.replace("Slot 4 (結構·通識)", "Slot 4 (結構·通識/優先)")
        if (old_usable == "偏計算題" and qid != "110-BC-53") or heavy_calc:
            tier_base = "C_偏計算"
        elif slot_role.startswith("Slot 5") and old_fat == "低" and any(
            k in full_text for k in ["國土", "都更", "危老", "非都市", "罰則", "罰鍰"]
        ):
            tier_base = "C_冷門行政"
        elif old_fat == "高" or any(
            k in full_text for k in ["開業證書", "雜項執照", "無障礙", "防火區劃", "挑空", "連續壁", "遮陽", "low-e"]
        ):
            tier_base = "A_核心必推"
        else:
            tier_base = "B_一般可用"

        tier, import_action = _finalize_tier_and_action(tier_base, diagram, heavy_calc, qid)
        if tier == "C1_冷門行政":
            slot_role = "Slot 5 (通識題庫)"
            phases = ["General_Trivia"]

        final_typos = old_typos if old_typos != "ALL" else typos
        return {
            "slot_role": slot_role,
            "phases_list": phases,
            "phase": ", ".join(phases),
            "week_range": ", ".join(dict.fromkeys(PHASE_WEEK_LABEL[p] for p in phases)),
            "confidence": "高信心 (已語意覆核)",
            "conflict_candidates": "-",
            "typologies": final_typos,
            "feature_trigger": old_feat or "-",
            "structural_material": mats,
            "tier": tier,
            "import_action": import_action,
            "reason": reason,
        }

    # 2. 113 & 114 Multi-phase + Cross-subject scoring
    if subj == "營建法規與實務":
        pool_scores = _score_phase_rules(full_text, BL_PHASE_RULES_V2, weight=2)
        admin_score = 0
        admin_tier = "B_一般可用"
        admin_reason = "一般法規實務與執業行政通識"
        for _slot_lbl, t_def, kws, rsn in BL_ADMIN_RULES_V2:
            hits = sum(1 for kw in kws if kw in full_text)
            if hits > 0:
                bonus = 4 if any(adm in full_text for adm in STRONG_ADMIN_STATUTE_KWS) else 2
                if hits * bonus > admin_score:
                    admin_score = hits * bonus
                    admin_tier = "C_冷門行政" if t_def.startswith("C_") else t_def
                    admin_reason = rsn

        # Cross-subject keyword expansion for non-pure-admin BL questions
        is_strong_admin = admin_score >= 4 or any(adm in full_text for adm in STRONG_ADMIN_STATUTE_KWS)
        if not is_strong_admin:
            for extra_rules in (BC_PHASE_RULES_V2, EC_PHASE_RULES_V2, ST_PHASE_RULES_V2):
                extra_scores = _score_phase_rules(full_text, extra_rules, weight=1)
                for ph, (sc, td, rsn) in extra_scores.items():
                    if ph in pool_scores:
                        prev_sc, prev_td, prev_rsn = pool_scores[ph]
                        pool_scores[ph] = (prev_sc + sc, prev_td, prev_rsn)
                    else:
                        pool_scores[ph] = (sc, "B_一般可用", f"跨科設計規範({rsn})")

        candidates: list[tuple[int, str, str, str, str]] = [
            (sc, ph, "Slot 1 (法規·當週)", td, rsn) for ph, (sc, td, rsn) in pool_scores.items()
        ]
        if admin_score > 0:
            candidates.append((admin_score, "General_Trivia", "Slot 5 (通識題庫)", admin_tier, admin_reason))

        base_slot = "Slot 1 (法規·當週)"
        if not candidates:
            phases = ["General_Trivia"]
            slot_role = "Slot 5 (通識題庫)"
            tier_base, reason = "B_一般可用", admin_reason
            confidence, conflict_str = "待複核 (未命中)", "未命中關鍵字(預設Slot 5)"
        else:
            phases, tier_base, reason, conflict_str = _select_multi_phases(candidates)
            slot_role = _slot_role_for_phases(base_slot, phases)
            confidence = "高信心 (多階段複合)" if len(phases) > 1 else "高信心"

    elif subj == "建築構造與施工":
        pool_scores = _score_phase_rules(full_text, BC_PHASE_RULES_V2, weight=2)
        trivia_score = 0
        trivia_tier = "B_一般可用"
        trivia_reason = "施工管理與建築材料通識"
        for t_def, kws, rsn in BC_TRIVIA_RULES_V2:
            hits = sum(1 for kw in kws if kw in full_text)
            if hits > 0 and hits * 2 > trivia_score:
                trivia_score = hits * 2
                trivia_tier = "C_冷門行政" if t_def.startswith("C_") else t_def
                trivia_reason = rsn

        candidates = [
            (sc, ph, "Slot 2 (構造·當週)", td, rsn) for ph, (sc, td, rsn) in pool_scores.items()
        ]
        if trivia_score > 0:
            candidates.append((trivia_score, "General_Trivia", "Slot 5 (通識題庫)", trivia_tier, trivia_reason))

        base_slot = "Slot 2 (構造·當週)"
        if not candidates:
            phases = ["General_Trivia"]
            slot_role = "Slot 5 (通識題庫)"
            tier_base, reason = "B_一般可用", trivia_reason
            confidence, conflict_str = "待複核 (未命中)", "未命中關鍵字(預設Slot 5)"
        else:
            phases, tier_base, reason, conflict_str = _select_multi_phases(candidates)
            slot_role = _slot_role_for_phases(base_slot, phases)
            confidence = "高信心 (多階段複合)" if len(phases) > 1 else "高信心"

    elif subj == "建築環境控制":
        base_slot = "Slot 3 (環控·優先/通識)"
        if any(k in full_text for k in ["decipol", "olf", "空氣品質管理法", "室內空氣品質標準"]):
            phases = ["General_Trivia"]
            slot_role = "Slot 5 (通識題庫)"
            tier_base, reason = "B_一般可用", "環控指標定義與法規數值冷知識"
            confidence, conflict_str = "高信心", "-"
        else:
            pool_scores = _score_phase_rules(full_text, EC_PHASE_RULES_V2, weight=2)
            if not pool_scores:
                phases = ["Universal_Pool"]
                slot_role = base_slot
                tier_base, reason = "B_一般可用", "建築物理與環控基礎原理（全週通識）"
                confidence, conflict_str = "高信心", "-"
            else:
                candidates = [(sc, ph, base_slot, td, rsn) for ph, (sc, td, rsn) in pool_scores.items()]
                phases, tier_base, reason, conflict_str = _select_multi_phases(candidates)
                slot_role = base_slot
                confidence = "高信心 (多階段複合)" if len(phases) > 1 else "高信心"

    else:  # 建築結構
        base_slot = "Slot 4 (結構·通識/優先)"
        pool_scores = _score_phase_rules(full_text, ST_PHASE_RULES_V2, weight=2)
        if not pool_scores:
            phases = ["Universal_Pool"]
            slot_role = base_slot
            tier_base, reason = "B_一般可用", "結構力學與耐震概念（全週通識）"
            confidence, conflict_str = "高信心", "-"
        else:
            candidates = [(sc, ph, base_slot, td, rsn) for ph, (sc, td, rsn) in pool_scores.items()]
            phases, tier_base, reason, conflict_str = _select_multi_phases(candidates)
            slot_role = base_slot
            confidence = "高信心 (多階段複合)" if len(phases) > 1 else "高信心"

    # 3. Apply all 58 explicit user review overrides
    if qid in USER_REVIEW_OVERRIDES:
        ov = USER_REVIEW_OVERRIDES[qid]
        phases = _order_phases(ov["phases"])
        slot_role = ov["slot_role"]
        if "typologies" in ov:
            typos = ov["typologies"]
        if "materials" in ov:
            mats = ov["materials"]
        confidence = "高信心 (人工確認)"
        conflict_str = " / ".join(phases) if len(phases) > 1 else "-"
        reason = f"{reason}｜{ov['note']}"
        if phases == ["General_Trivia"] and tier_base == "A_核心必推":
            tier_base = "B_一般可用"

    tier, import_action = _finalize_tier_and_action(tier_base, diagram, heavy_calc, qid)
    return {
        "slot_role": slot_role,
        "phases_list": phases,
        "phase": ", ".join(phases),
        "week_range": ", ".join(dict.fromkeys(PHASE_WEEK_LABEL[p] for p in phases)),
        "confidence": confidence,
        "conflict_candidates": conflict_str,
        "typologies": typos,
        "feature_trigger": feat,
        "structural_material": mats,
        "tier": tier,
        "import_action": import_action,
        "reason": reason,
    }


def _style_row_cells(ws, r_idx: int, q: dict, styles: dict):
    if "Slot 5" in q["slot_role"]:
        ws.cell(row=r_idx, column=4).fill = styles["slot5"]
    if q["confidence"].startswith("待複核"):
        ws.cell(row=r_idx, column=7).fill = styles["conflict"]
    elif q["confidence"].startswith("高信心 (多階段") or q["confidence"].startswith("高信心 (人工"):
        ws.cell(row=r_idx, column=7).fill = styles["multi"]

    tier_cell = ws.cell(row=r_idx, column=12)
    if q["tier"] == "A_核心必推":
        tier_cell.fill = styles["tier_a"]
    elif q["tier"] == "C1_冷門行政":
        tier_cell.fill = styles["tier_c"]
    elif q["tier"] == "C2_偏繁雜手算":
        tier_cell.fill = styles["tier_c"]
    elif q["tier"] == "D_真缺圖":
        tier_cell.fill = styles["tier_d"]


def parse_answer_pdf(path: Path, expected: int) -> dict[int, str]:
    """Parse official MOEX standard answer table PDF into {qnum: 'A'|'B'|'C'|'D'}."""
    ans_map: dict[int, str] = {}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for tbl in page.extract_tables():
                if len(tbl) >= 2 and tbl[0] and tbl[0][0] == "題號":
                    for q_lbl, val in zip(tbl[0][1:], tbl[1][1:]):
                        m = re.search(r"(\d+)", q_lbl or "")
                        if m and val and val.strip():
                            qn = int(m.group(1))
                            ans = val.strip().upper()
                            if qn <= expected and ans in {"A", "B", "C", "D"}:
                                ans_map[qn] = ans
    assert len(ans_map) == expected, f"{path.name}: expected {expected} answers, got {len(ans_map)}"
    return ans_map


def load_all_classified_questions() -> tuple[dict[str, list[dict]], dict[str, dict[str, int]], list[dict]]:
    """Parse all 12 exam PDFs + 12 official answer PDFs and classify all 720 questions."""
    all_by_subject: dict[str, list[dict]] = {cfg[1]: [] for cfg in SUBJECTS_CFG}
    year_counts: dict[str, dict[str, int]] = {y: {} for y in YEARS}
    conflict_rows: list[dict] = []

    for y in YEARS:
        for fstem, sname, code, has_essay, expected in SUBJECTS_CFG:
            qs = parse_pdf(EXAM_DIR / f"{y}{fstem}.pdf", sname, code, y, has_essay, expected)
            ans_map = parse_answer_pdf(ANS_DIR / f"{y}{fstem}答案.pdf", expected)
            for q in qs:
                q["answer"] = ans_map[q["qnum"]]
                q.update(classify_question_phase(q))
                if q["confidence"].startswith("待複核"):
                    conflict_rows.append(q)
            all_by_subject[sname].extend(qs)
            year_counts[y][sname] = len(qs)

    return all_by_subject, year_counts, conflict_rows


def build_phase_excel():
    subjects_cfg = SUBJECTS_CFG
    all_by_subject, year_counts, conflict_rows = load_all_classified_questions()

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "總覽統計"
    ws_conf = wb.create_sheet("衝突複核清單")

    styles = {
        "header_fill": PatternFill("solid", fgColor="1E293B"),
        "header_font": Font(color="FFFFFF", bold=True),
        "total_fill": PatternFill("solid", fgColor="E2E8F0"),
        "total_font": Font(bold=True),
        "slot5": PatternFill("solid", fgColor="EFF6FF"),
        "conflict": PatternFill("solid", fgColor="FEE2E2"),
        "multi": PatternFill("solid", fgColor="F0FDF4"),
        "tier_a": PatternFill("solid", fgColor="DCFCE7"),
        "tier_c": PatternFill("solid", fgColor="F1F5F9"),
        "tier_d": PatternFill("solid", fgColor="FEF3C7"),
    }

    sum_headers = [
        "科目",
        "總題數",
        "S1 (W1-2) 池容量",
        "S2 (W3-4) 池容量",
        "S3 (W5-6) 池容量",
        "S4 (W7-8) 池容量",
        "全週通識池",
        "Slot 5 通識池",
        "多階段複合題",
        "可匯入(A+B+C1)",
        "跳過(C2手算)",
        "跳過(D真缺圖)",
        "高信心",
        "待複核(未命中)",
    ]
    ws_sum.append(sum_headers)
    for cell in ws_sum[1]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
        cell.alignment = Alignment(horizontal="center", vertical="center")

    detail_headers = [
        "年份",
        "題目ID",
        "題號",
        "AI 判定槽位",
        "所屬階段 (Phase)",
        "對應週次 (8週制)",
        "信心度",
        "複合階段標籤",
        "適用建築類組",
        "空間特徵觸發",
        "結構材料 (Wood/Steel/RC)",
        "推薦等級",
        "匯入建議",
        "分類依據說明",
        "題幹",
        "選項 A",
        "選項 B",
        "選項 C",
        "選項 D",
        "標準答案",
        "人工確認 (✅/❌)",
        "人工修改階段/槽位",
        "人工備註",
    ]

    # Build Conflict Sheet (only unresolved unhit items)
    ws_conf.append(detail_headers)
    for cell in ws_conf[1]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for q in conflict_rows:
        ws_conf.append([
            int(q["year"]),
            q["id"],
            q["qnum"],
            q["slot_role"],
            q["phase"],
            q["week_range"],
            q["confidence"],
            q["conflict_candidates"],
            q["typologies"],
            q["feature_trigger"],
            q["structural_material"],
            q["tier"],
            q["import_action"],
            q["reason"],
            q["stem"],
            q["options"][0],
            q["options"][1],
            q["options"][2],
            q["options"][3],
            q["answer"],
            "",
            "",
            "",
        ])
        _style_row_cells(ws_conf, ws_conf.max_row, q, styles)
    ws_conf.freeze_panes = "D2"

    # Build 4 Subject Sheets + Collect Summary Stats
    summary_rows = []
    grand = [0] * 13
    mat_stats: dict[str, dict[str, int]] = {}
    bl_typo_stats = {"specific": 0, "all": 0, "specific_import": 0, "all_import": 0}

    for _, sname, _, _, _ in subjects_cfg:
        qs = all_by_subject[sname]
        ws = wb.create_sheet(sname)
        ws.append(detail_headers)
        for cell in ws[1]:
            cell.fill = styles["header_fill"]
            cell.font = styles["header_font"]
            cell.alignment = Alignment(horizontal="center", vertical="center")

        c_s1 = c_s2 = c_s3 = c_s4 = c_univ = c_slot5 = c_multi = 0
        c_imp = c_skip_c2 = c_skip_d = c_hi = c_conf = 0
        mat_stats[sname] = {"Wood": 0, "Steel": 0, "RC": 0, "複合材料": 0, "ALL": 0}

        for q in qs:
            phs = q["phases_list"]
            if "S1_Site" in phs:
                c_s1 += 1
            if "S2_Grid" in phs:
                c_s2 += 1
            if "S3_Plan" in phs:
                c_s3 += 1
            if "S4_Detail" in phs:
                c_s4 += 1
            if "Universal_Pool" in phs:
                c_univ += 1
            if "General_Trivia" in phs:
                c_slot5 += 1
            if len(phs) > 1:
                c_multi += 1

            is_imp = q["import_action"].startswith("匯入")
            if is_imp:
                c_imp += 1
            elif q["tier"] == "C2_偏繁雜手算":
                c_skip_c2 += 1
            else:
                c_skip_d += 1

            if q["confidence"].startswith("高信心"):
                c_hi += 1
            else:
                c_conf += 1

            sm = q["structural_material"]
            if sm == "ALL":
                mat_stats[sname]["ALL"] += 1
            elif "," in sm:
                mat_stats[sname]["複合材料"] += 1
            elif sm in mat_stats[sname]:
                mat_stats[sname][sm] += 1

            if sname == "營建法規與實務":
                if q["typologies"] != "ALL":
                    bl_typo_stats["specific"] += 1
                    if is_imp:
                        bl_typo_stats["specific_import"] += 1
                else:
                    bl_typo_stats["all"] += 1
                    if is_imp:
                        bl_typo_stats["all_import"] += 1

            ws.append([
                int(q["year"]),
                q["id"],
                q["qnum"],
                q["slot_role"],
                q["phase"],
                q["week_range"],
                q["confidence"],
                q["conflict_candidates"],
                q["typologies"],
                q["feature_trigger"],
                q["structural_material"],
                q["tier"],
                q["import_action"],
                q["reason"],
                q["stem"],
                q["options"][0],
                q["options"][1],
                q["options"][2],
                q["options"][3],
                q["answer"],
                "",
                "",
                "",
            ])
            _style_row_cells(ws, ws.max_row, q, styles)
        ws.freeze_panes = "D2"

        total_n = len(qs)
        assert c_imp + c_skip_c2 + c_skip_d == total_n
        assert c_hi + c_conf == total_n

        nums = [total_n, c_s1, c_s2, c_s3, c_s4, c_univ, c_slot5, c_multi, c_imp, c_skip_c2, c_skip_d, c_hi, c_conf]
        for i, val in enumerate(nums):
            grand[i] += val
        row_stat = [sname, *nums]
        ws_sum.append(row_stat)
        summary_rows.append(row_stat)

    ws_sum.append(["合計 (3年720題)", *grand])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = styles["total_fill"]
        cell.font = styles["total_font"]

    # Year x Subject table
    ws_sum.append([])
    ws_sum.append(["年份 \\ 科目", "營建法規與實務", "建築構造與施工", "建築結構", "建築環境控制", "年份合計"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
    for y in YEARS:
        yc = year_counts[y]
        ws_sum.append([
            f"{y} 年",
            yc["營建法規與實務"],
            yc["建築構造與施工"],
            yc["建築結構"],
            yc["建築環境控制"],
            sum(yc.values()),
        ])

    # Structural Material distribution table
    ws_sum.append([])
    ws_sum.append(["結構材料分佈 \\ 科目", "Wood (木構)", "Steel (鋼構)", "RC (混凝土)", "複合材料 (如SRC)", "ALL (通用)"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
    mat_grand = [0, 0, 0, 0, 0]
    for _, sname, _, _, _ in subjects_cfg:
        ms = mat_stats[sname]
        vals = [ms["Wood"], ms["Steel"], ms["RC"], ms["複合材料"], ms["ALL"]]
        for i, v in enumerate(vals):
            mat_grand[i] += v
        ws_sum.append([sname, *vals])
    ws_sum.append(["材料合計", *mat_grand])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = styles["total_fill"]
        cell.font = styles["total_font"]

    # Law Typology Coverage table
    ws_sum.append([])
    ws_sum.append(["法規建築類組標籤覆蓋率 (Slot 1)", "總題數", "可匯入數 (A+B+C1)", "佔比"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
    bl_total = bl_typo_stats["specific"] + bl_typo_stats["all"]
    ws_sum.append([
        "特定建築類組優先 (如 H2/B4/D3/C1/A1...)",
        bl_typo_stats["specific"],
        bl_typo_stats["specific_import"],
        f"{(bl_typo_stats['specific'] / bl_total * 100):.1f}%",
    ])
    ws_sum.append([
        "ALL (通用法規／跨類組)",
        bl_typo_stats["all"],
        bl_typo_stats["all_import"],
        f"{(bl_typo_stats['all'] / bl_total * 100):.1f}%",
    ])

    ws_std = wb.create_sheet("4階段共用分類標準表")
    ws_std.append(["階段代碼", "設計核心任務", "4週制", "8週制", "16週制", "對應法規 / 構造 / 環控 / 結構主題"])
    for cell in ws_std[1]:
        cell.fill = styles["header_fill"]
        cell.font = styles["header_font"]
    for row in PHASE_STANDARDS_TABLE:
        ws_std.append(list(row))

    for ws in wb.worksheets:
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 10), 46)

    wb.save(OUTPUT_XLSX)
    return summary_rows, grand, len(conflict_rows)


if __name__ == "__main__":
    rows, grand, n_conf = build_phase_excel()
    print(f"Generated {OUTPUT_XLSX.name} (Total={grand[0]}, Unresolved={n_conf})\n")
    for r in rows:
        print(
            f"{r[0]:10s} | Total={r[1]:3d} | S1={r[2]:2d} S2={r[3]:2d} S3={r[4]:2d} S4={r[5]:2d} Univ={r[6]:2d} Slot5={r[7]:3d} Multi={r[8]:2d} | Import={r[9]:3d} SkipC2={r[10]:2d} SkipD={r[11]:2d} | Hi={r[12]:3d} Conf={r[13]:2d}"
        )
    print(
        f"{'合計':10s} | Total={grand[0]:3d} | S1={grand[1]:2d} S2={grand[2]:2d} S3={grand[3]:2d} S4={grand[4]:2d} Univ={grand[5]:2d} Slot5={grand[6]:3d} Multi={grand[7]:2d} | Import={grand[8]:3d} SkipC2={grand[9]:2d} SkipD={grand[10]:2d} | Hi={grand[11]:3d} Conf={grand[12]:2d}"
    )
