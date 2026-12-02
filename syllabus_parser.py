import io
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pdfplumber

from engine import get_phase_for_week
from schemas import ProjectFeatures, SyllabusParseResponse

# Official Taiwan Building Use Groups (建築物使用類組使用項目舉例 - 24類)
TYPOLOGY_RULES: List[Tuple[str, List[str]]] = [
    ("A1", ["戲院", "劇院", "電影院", "演藝場", "歌廳", "觀覽場", "體育館", "音樂廳", "社教館", "社區活動中心", "劇場", "親子劇場", "小劇場", "實驗劇場", "黑盒子", "舞台", "觀眾席", "排練場", "展演空間"]),
    ("A2", ["車站", "候船室", "水運客站", "航空站", "飛機場大廈"]),
    ("B1", ["視聽歌唱", "ktv", "三溫暖", "舞廳", "舞場", "酒家", "酒吧", "夜總會", "遊藝場", "俱樂部", "電子遊戲場"]),
    ("B2", ["百貨公司", "百貨商場", "超級市場", "零售市場", "展覽場", "展覽館", "量販店", "批發場所", "商業出租"]),
    ("B3", ["飲酒店", "啤酒屋", "小吃街", "餐廳", "飲食店", "飲料店", "咖啡店", "茶藝館"]),
    ("B4", ["觀光旅館", "國際觀光旅館", "旅館", "旅社", "賓館", "飯店", "商旅", "青年旅館", "背包客"]),
    ("C1", ["變電所", "飛機庫", "汽車修理場", "修車廠", "特殊工作場", "自來水廠", "屠宰場", "發電場", "廢棄物處理場", "污水處理場"]),
    ("C2", ["倉庫", "倉儲場", "洗車場", "書庫", "貨物輸配所", "攝影場", "攝影棚", "攝影區", "實驗室", "一般工場", "工作場", "工廠", "構築工坊", "專業工坊", "多功能工坊"]),
    ("D1", ["保齡球館", "溜冰場", "游泳池", "球類運動場", "兒童樂園", "健身房", "健身休閒中心", "公共浴室", "溫泉", "撞球場", "高爾夫球練習場"]),
    ("D2", ["會議廳", "展示廳", "展示館", "展示用途", "博物館", "美術館", "圖書館", "水族館", "科學館", "陳列館", "資料館", "歷史文物館", "天文臺", "藝術館"]),
    ("D3", ["小學教室", "國民小學", "國小"]),
    ("D4", ["國中", "高中", "專科學校", "學院", "大學", "教學大樓", "複合教學與研發", "教學與研發", "教學部分", "大學部", "研發工作室", "研發人員", "博碩士生", "文大用地"]),
    ("D5", ["補習班", "訓練班", "兒童課後照顧"]),
    ("E", ["寺廟", "寺院", "廟宇", "教堂", "教會", "宗祠", "家廟", "宗教", "禮廳", "靈堂", "納骨堂", "殯儀館", "宣教"]),
    ("F1", ["醫院", "療養院", "診所", "護理之家", "產後護理", "長期照顧"]),
    ("F2", ["身心障礙福利機構", "啟智學校", "精神復健機構"]),
    ("F3", ["幼兒園", "托嬰中心", "早期療育", "安置教養機構"]),
    ("F4", ["精神病院", "監獄", "看守所", "感化院", "收容中心"]),
    ("G1", ["金融機構", "證券交易", "票券金融", "銀行營業", "郵局營業"]),
    ("G2", ["政府機關", "公務機關", "事務所", "辦公室", "k書中心", "動畫影片製作"]),
    ("G3", ["衛生所", "健康中心", "捐血中心", "美容院", "洗衣店", "動物收容", "便利商店", "店舖"]),
    ("H1", ["民宿", "宿舍", "招待所", "安養機構", "老人福利機構"]),
    ("H2", ["集合住宅", "共享公寓", "共用公寓", "住宿空間", "住宿單元", "住宅", "農舍", "co-living", "coliving"]),
    ("I", ["化工原料", "礦油行", "瓦斯行", "石油煉製", "爆竹煙火", "加油站", "加氣站"]),
]

FEATURE_SYNONYMS: Dict[str, List[str]] = {
    "has_mezzanine": ["夾層", "loft", "複層", "樓中樓"],
    "has_basement_parking": ["地下一層汽機車停車", "地下停車", "地下室停車", "地下層停車", "地下停車場"],
    "has_atrium": ["挑空", "中庭", "挑高大廳", "主集會堂", "大型挑高"],
    "has_mep_plant_rooms": ["台電機房", "電信機房", "發電機房", "消防機房", "空調機房", "設備機房", "水箱室"],
    "requires_barrier_free_units": ["無障礙", "行動不便", "輪椅", "通用設計", "殘障"],
}

NEGATION_OR_WEAK_MARKERS = [
    "不設",
    "無需",
    "不需要",
    "免設",
    "僅須標示",
    "僅需標示",
    "不包括",
    "不得設",
    "無須",
]


TYPOLOGY_DISPLAY_NAMES: Dict[str, str] = {
    "A1": "集會演藝建築",
    "A2": "交通運輸站體",
    "B1": "娛樂視聽場所",
    "B2": "商業商場建築",
    "B3": "餐飲飲食空間",
    "B4": "旅館住宿建築",
    "C1": "特殊工業廠房",
    "C2": "一般工場與工作場",
    "D1": "休閒運動場所",
    "D2": "文化展示與圖書館",
    "D3": "小學教學建築",
    "D4": "大專院校教學研發建築",
    "D5": "文康補習訓練場所",
    "E": "宗教設施建築",
    "F1": "醫療照護建築",
    "F2": "社福與特殊教育機構",
    "F3": "幼教與托育機構",
    "F4": "收容與矯正機構",
    "G1": "金融營業場所",
    "G2": "辦公與行政建築",
    "G3": "社區服務與店舖",
    "H1": "宿舍與安養照護建築",
    "H2": "集合住宅建築",
    "I": "危險物品儲藏場所",
}

TYPOLOGY_ENGLISH_LABELS: Dict[str, str] = {
    "A1": "A-1 · Assembly & Performing Arts",
    "A2": "A-2 · Transportation Terminals",
    "B1": "B-1 · Entertainment & Nightlife",
    "B2": "B-2 · Department Stores & Retail Markets",
    "B3": "B-3 · Dining & Food Service",
    "B4": "B-4 · Hotels & Lodging",
    "C1": "C-1 · Special Industrial & Heavy Plants",
    "C2": "C-2 · General Factories, Labs & Workshops",
    "D1": "D-1 · Sports, Fitness & Recreation",
    "D2": "D-2 · Museums, Libraries & Exhibition Halls",
    "D3": "D-3 · Elementary Schools",
    "D4": "D-4 · Secondary Schools & Universities",
    "D5": "D-5 · Cram Schools & Training Centers",
    "E": "E · Religious & Memorial Facilities",
    "F1": "F-1 · Hospitals & Medical Care",
    "F2": "F-2 · Social Welfare & Special Education",
    "F3": "F-3 · Kindergartens & Childcare",
    "F4": "F-4 · Rehabilitation & Correctional Facilities",
    "G1": "G-1 · Financial & Banking Institutions",
    "G2": "G-2 · Offices & Administrative Buildings",
    "G3": "G-3 · Community Services, Clinics & Shops",
    "H1": "H-1 · Dormitories & Senior Care Housing",
    "H2": "H-2 · Residential & Multi-Family Housing",
    "I": "I · Hazardous Materials Storage & Plants",
}


def extract_text_and_heading_from_pdf_bytes(pdf_bytes: bytes) -> Tuple[str, Optional[str]]:
    """Extract NFKC-normalized text and the largest-font heading on page 1."""
    page1_heading: Optional[str] = None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        if pdf.pages:
            chars = pdf.pages[0].chars
            if chars:
                max_size = max(c.get("size", 0) for c in chars)
                if max_size >= 14:
                    big_chars = [
                        c for c in chars if abs(c.get("size", 0) - max_size) <= 0.5
                    ]
                    candidate = unicodedata.normalize(
                        "NFKC", "".join(c.get("text", "") for c in big_chars).strip()
                    )
                    if 2 <= len(candidate) <= 60:
                        page1_heading = candidate

        pages_text = [
            unicodedata.normalize("NFKC", (page.extract_text() or "").strip())
            for page in pdf.pages
        ]
    return "\n".join(t for t in pages_text if t), page1_heading


def _extract_title(
    text: str,
    page1_heading: Optional[str],
    typology_primary: str,
    typology_secondary: Optional[str],
) -> str:
    match = re.search(r"(?:第[一二三四]次設計(?:主題)?|設計主題)\s*[:：\s]\s*(.+)", text)
    if match:
        return match.group(1).strip()
    if page1_heading:
        return page1_heading
    primary_name = TYPOLOGY_DISPLAY_NAMES.get(typology_primary, typology_primary)
    if typology_secondary:
        sec_name = TYPOLOGY_DISPLAY_NAMES.get(typology_secondary, typology_secondary)
        return f"{primary_name}（複合{sec_name}）"
    return primary_name


def _detect_country(text: str) -> str:
    tw_markers = ["台灣", "臺灣", "台北", "臺北", "台中", "臺中", "高雄", "新北", "竹北", "新竹", "建築技術規則"]
    if any(m in text for m in tw_markers):
        return "TW"
    return "TW"


def _extract_program_section(text: str) -> str:
    """Extract the core '空間需求 / 空間內容' section to avoid surrounding-site noise."""
    start_match = re.search(r"(?:空間需求(?:說明)?|空間內容(?:和面積建議)?|空間配置)\s*[:：]?", text)
    if not start_match:
        return ""
    sub = text[start_match.start() :]
    end_match = re.search(r"(?:評圖要求|評圖要項|成果要求|繪圖練習)", sub)
    return sub[: end_match.start()] if end_match else sub


def _strip_site_context(text: str) -> str:
    """Remove surrounding neighborhood/site description sections that mention neighboring buildings."""
    cleaned = re.sub(
        r"(?:基地環境|區位及環境概述|基地簡介|鄰近環境|\n基地\n).*?(?=學習重點|設計需求|設計目的|空間需求|空間內容|■基地|基地範圍)",
        "",
        text,
        flags=re.DOTALL,
    )
    return cleaned


def _detect_typologies(text: str, warnings: List[str]) -> Tuple[str, Optional[str]]:
    program_text = _extract_program_section(text)
    body_text = _strip_site_context(text)

    heading_match = re.search(r"(?:第[一二三四]次設計(?:主題)?|設計主題)\s*[:：\s]\s*(.+)", text)
    heading_lower = heading_match.group(1).strip().lower() if heading_match else ""
    program_lower = program_text.lower()
    body_lower = body_text.lower()

    scored: List[Tuple[int, str]] = []
    for code, keywords in TYPOLOGY_RULES:
        score = 0
        for kw in keywords:
            kw_l = kw.lower()
            score += heading_lower.count(kw_l) * 5
            score += program_lower.count(kw_l) * 3
            score += body_lower.count(kw_l)
        if score > 0:
            scored.append((score, code))

    if not scored:
        warnings.append("未能從 PDF 明確辨識建築類型，已預設為 H2，請手動確認。")
        return "H2", None

    scored.sort(key=lambda item: item[0], reverse=True)
    primary = scored[0][1]
    secondary = scored[1][1] if len(scored) > 1 else None
    return primary, secondary


def _detect_total_weeks(text: str, warnings: List[str]) -> Tuple[int, bool]:
    # Count schedule rows like "一 2/22" .. "十六 6/06"
    cn_rows = re.findall(
        r"^[一二三四五六七八九十]+\s+\d{1,2}/\d{1,2}",
        text,
        re.MULTILINE,
    )
    if cn_rows:
        return min(max(len(cn_rows), 1), 8), True

    num_matches = re.findall(r"(?:第\s*(\d{1,2})\s*[週周]|Week\s*(\d{1,2}))", text, re.IGNORECASE)
    flat_nums = [int(a or b) for a, b in num_matches if (a or b)]
    if flat_nums:
        max_w = max(flat_nums)
        clamped = min(max(max_w, 1), 8)
        if max_w > 8:
            warnings.append(f"PDF 出現第 {max_w} 週，已依 8 週制上限調整為 {clamped} 週。")
        return clamped, True

    warnings.append("未偵測到明確週次進度表，已預設總週數為 8 週，可自行調整（1-8 週）。")
    return 8, False


def _detect_features(text: str, warnings: List[str]) -> ProjectFeatures:
    lower_text = text.lower()
    detected: Dict[str, bool] = {}

    for flag, keywords in FEATURE_SYNONYMS.items():
        flag_val = False
        for kw in keywords:
            idx = lower_text.find(kw.lower())
            if idx == -1:
                continue
            window_start = max(0, idx - 18)
            window_end = min(len(text), idx + len(kw) + 18)
            context = text[window_start:window_end]
            if any(neg in context for neg in NEGATION_OR_WEAK_MARKERS):
                warnings.append(f"偵測到「{kw}」但附近出現否定/限制詞，已保守設為 False，請確認。")
                continue
            flag_val = True
            break
        detected[flag] = flag_val

    if "停車需求" in text and not detected["has_basement_parking"]:
        if any(neg in text for neg in ["僅須標示進出車道", "僅需標示進出車道"]):
            warnings.append("偵測到「停車需求：僅須標示進出車道」，未強制要求地下停車場，has_basement_parking 設為 False，請確認。")

    return ProjectFeatures(**detected)


def parse_syllabus_pdf(pdf_bytes: bytes, file_name: str) -> SyllabusParseResponse:
    """Parse a studio assignment PDF into the unified ProjectProfile draft."""
    text, page1_heading = extract_text_and_heading_from_pdf_bytes(pdf_bytes)
    warnings: List[str] = []

    if not text:
        warnings.append("PDF 未包含可擷取文字（可能為掃描圖檔），已套用預設值，請手動設定。")

    country = _detect_country(text)
    typology_primary, typology_secondary = _detect_typologies(text, warnings)
    title = _extract_title(text, page1_heading, typology_primary, typology_secondary)
    total_weeks, has_explicit_schedule = _detect_total_weeks(text, warnings)
    features = _detect_features(text, warnings)

    current_week = 1
    feature_flags = [k for k, v in features.model_dump().items() if v]

    return SyllabusParseResponse(
        project_id="ntust_coliving_01",
        file_name=file_name,
        title=title,
        country=country,
        typology=typology_primary,
        typology_primary=typology_primary,
        typology_secondary=typology_secondary,
        total_weeks=total_weeks,
        current_week=current_week,
        phase=get_phase_for_week(current_week),
        has_explicit_schedule=has_explicit_schedule,
        features=features,
        feature_flags=feature_flags,
        warnings=warnings,
    )
