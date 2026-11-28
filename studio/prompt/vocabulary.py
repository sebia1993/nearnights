"""Explicit bilingual vocabulary. Longest aliases have precedence."""
import re

OBJECTS = {
    "ai 반도체 칩": ("technology", "ai_chip"), "ai 반도체": ("technology", "ai_chip"),
    "ai 칩": ("technology", "ai_chip"), "반도체 칩": ("technology", "ai_chip"),
    "반도체": ("technology", "ai_chip"), "ai chip": ("technology", "ai_chip"),
    "semiconductor chip": ("technology", "ai_chip"), "processor": ("technology", "ai_chip"),
    "pcb": ("technology", "ai_chip"), "메인보드": ("technology", "ai_chip"),
    "회로 기판": ("technology", "ai_chip"), "circuit board": ("technology", "ai_chip"),
    "구체": ("abstract", "sphere"), "sphere": ("abstract", "sphere"), "spheres": ("abstract", "sphere"),
    "큐브": ("abstract", "cube"), "정육면체": ("abstract", "cube"), "cube": ("abstract", "cube"),
    "cubes": ("abstract", "cube"), "원통": ("abstract", "cylinder"), "cylinder": ("abstract", "cylinder"),
    "cylinders": ("abstract", "cylinder"), "링": ("abstract", "ring"), "ring": ("abstract", "ring"),
    "rings": ("abstract", "ring"), "torus": ("abstract", "ring"),
    "원형 제품 전시대": ("product", "round_podium"), "원형 전시대": ("product", "round_podium"),
    "제품 전시대": ("product", "round_podium"), "원형 받침대": ("product", "round_podium"),
    "round product podium": ("product", "round_podium"), "round podium": ("product", "round_podium"),
    "product podium": ("product", "round_podium"), "podium": ("product", "round_podium"),
    "사각 제품 전시대": ("product", "square_podium"), "사각 전시대": ("product", "square_podium"),
    "사각 받침대": ("product", "square_podium"), "square podium": ("product", "square_podium"),
}
COLORS = {
    "검은색": "#000000", "검정색": "#000000", "검정": "#000000", "black": "#000000",
    "흰색": "#FFFFFF", "하얀색": "#FFFFFF", "white": "#FFFFFF",
    "파란색": "#008CFF", "파랑": "#008CFF", "blue": "#008CFF",
    "빨간색": "#FF0000", "빨강": "#FF0000", "red": "#FF0000",
    "초록색": "#00A650", "녹색": "#00A650", "green": "#00A650",
    "보라색": "#8000FF", "보라": "#8000FF", "purple": "#8000FF", "violet": "#8000FF",
    "금색": "#FFD700", "gold": "#FFD700", "은색": "#C0C0C0", "silver": "#C0C0C0",
    "주황색": "#FF8C00", "orange": "#FF8C00", "노란색": "#FFFF00", "yellow": "#FFFF00",
    "분홍색": "#FF69B4", "pink": "#FF69B4", "베이지": "#D8C3A5", "beige": "#D8C3A5",
    "회색": "#808080", "gray": "#808080", "grey": "#808080",
    "청록색": "#00FFFF", "cyan": "#00FFFF",
}
MATERIALS = {"금속 재질":"metal", "금속":"metal", "metallic":"metal", "metal":"metal",
             "유리":"glass", "glass":"glass", "플라스틱":"plastic", "plastic":"plastic",
             "세라믹":"ceramic", "ceramic":"ceramic", "무광":"matte", "matte":"matte"}
LIGHTING = {"스튜디오 조명":"studio", "studio lighting":"studio", "studio light":"studio",
            "네온 조명":"neon", "네온":"neon", "neon lighting":"neon", "neon":"neon",
            "자연광":"natural", "natural light":"natural", "역광":"backlight", "backlight":"backlight"}
CAMERA = {"정면":"front", "front view":"front", "측면":"side", "side view":"side",
          "상단":"top", "탑뷰":"top", "top view":"top", "top down":"top",
          "아이소메트릭":"isometric", "isometric":"isometric"}
POSITION = {"왼쪽 배치":"left", "좌측 배치":"left", "left aligned":"left", "left position":"left",
            "오른쪽 배치":"right", "우측 배치":"right", "right aligned":"right", "right position":"right",
            "중앙 배치":"center", "중앙":"center", "centered":"center", "center position":"center"}
COPY = {"왼쪽 여백":"left", "좌측 여백":"left", "left copy space":"left",
        "오른쪽 여백":"right", "우측 여백":"right", "right copy space":"right",
        "여백 없음":"none", "no copy space":"none"}
BACKGROUND = {"단색 배경":"solid", "solid background":"solid", "그라데이션 배경":"gradient",
              "gradient background":"gradient", "스튜디오 배경":"studio", "studio background":"studio"}
STYLE = {"미니멀":"minimal", "미니멀리즘":"minimal", "minimal":"minimal", "minimalist":"minimal",
         "미래지향적":"futuristic", "futuristic":"futuristic", "사실적":"realistic", "realistic":"realistic",
         "고급스러운":"luxury", "luxury":"luxury"}
QUALITY = {"미리보기":25, "preview quality":25, "preview":25,
           "일반 제작":50, "normal quality":50, "최종 제작":100, "최종 품질":100, "final quality":100}
FORMATS = {"png":"PNG", "jpeg":"JPEG", "jpg":"JPEG"}
SAVE_BLEND = {"save blend":True, "save .blend":True, "블렌더 파일 저장":True, ".blend 저장":True}
VARIATIONS = {"디자인 변형":True, "variation":True, "variations":True,
              "변형 없음":False, "fixed composition":False}


def aliases(mapping: dict) -> str:
    parts = []
    for phrase in sorted(mapping, key=lambda x: (-len(x), x)):
        item = re.escape(phrase).replace(r"\ ", r"\s+")
        if re.match(r"[a-z0-9]", phrase):
            item = r"(?<![a-z0-9])" + item
        if re.search(r"[a-z0-9]$", phrase):
            item += r"(?![a-z0-9])"
        parts.append(item)
    return "(?:" + "|".join(parts) + ")"
