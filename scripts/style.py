import os
import re

"""Style and scene prompt builder for cinematic 3D documentary visuals. v7.1: creative freedom on image lettering + focused character identity references.

v6.8.1: แก้ prompt ภาพ 5 จุด
  - ฟิลด์ main_subject/visual_action/must_show/color_mood/visual_continuity/character_action ต้องเป็นอังกฤษ (ข้อความไทยถูกทิ้งพร้อม WARNING)
  - ไม่กำหนดแนวทางเกี่ยวกับตัวหนังสือ/สัญลักษณ์ใน prompt ภาพ เพื่อให้โมเดลเลือกองค์ประกอบภาพได้เอง
  - รวมคำสั่งมิติ/แสงเงาเป็นบล็อกเดียว ย่อ character_instruction ย้าย character_action เป็น mandatory (prompt ≤ 2400)
  - เขียนคำสั่งทั้งหมดเป็นเชิงบวก (ไม่มี no/never/without)
  - ฉาก 1 (hero_center): ตัวละครเป็นตัวประกอบ เล็กกว่าวัตถุหลักเสมอ ตรงกับกฎใน 1_generate_script.py
v4.7: ตัวละครประจำคลิป 2 ตัว (OZONE เด็กชายนักสำรวจ + ORBI หุ่นยนต์ลอยตัวคู่ใจ)
  - รูปลักษณ์มาจากภาพอ้างอิงแบบ focused (assets/characters/ozone.png และ robot.png) ส่งเข้า FLUX.2 klein ผ่าน input_image_N
    AI เขียนบทไม่ต้องบรรยายหน้าตา/ชุดของตัวละคร เขียนเฉพาะท่าทาง สีหน้า และตำแหน่งตามเนื้อหา (ระบบใส่รูปลักษณ์ให้เอง)
  - ฟิลด์ characters ต่อฉาก = ["ozone","robot"] (ว่าง = ไม่มีตัวละคร ไม่ส่งภาพอ้างอิง) ฉากที่มีตัวละครถือเป็น has_living = true เสมอ
  - ลำดับภาพอ้างอิงที่ส่ง = ลำดับใน CHARACTERS (ozone ก่อน robot) และประโยคใน prompt อ้างว่า "first/second attached image"
    ตามภาพที่ส่งจริงของฉากนั้น (ไม่ผูกกับเลข 0/1 ของ input_image_N)
  - ปิดทั้งระบบด้วย CHARACTERS_ENABLED=0

v5.7: ใช้สไตล์ภาพชุดเดียวกันกับรูปร่างจริงทั้งฉากมีชีวิตและไม่มีชีวิต ฉากทุกฉากจึงดูเป็นภาพชุดเดียวกัน
  - สิ่งมีชีวิต = kawaii chibi (มีหน้าตา) ตามเดิม
  - ฉากไม่มีชีวิตรักษารูปร่าง วัสดุ และโครงสร้างจริง ใช้สไตล์ cinematic 3D เป็นรูปแบบการเรนเดอร์
  - ประเภทฉากมาจากฟิลด์ has_living ที่ AI ระบุต่อฉาก; ถ้าไม่มี/ไม่ถูกต้องใช้ IDENTITY LOCK เป็นตัวสำรอง
  - ฉากมีชีวิต: OZONE/ORBI คงดีไซน์ chibi; สิ่งมีชีวิตอื่นและวัตถุรอบข้างรักษารูปร่างจริง
  - มุมกล้องแยก 2 ชุด (SHOTS_LIVING / SHOTS_NONLIVING) ชุดไม่มีชีวิตไม่มีคำว่า "characters"

v4.3: แยกสไตล์ตามฉาก (style_for) ฉากไม่มีสิ่งมีชีวิตไม่มีคำว่า eyes/kawaii เลย แก้ปัญหาสมองมีลูกตา

v4.2: น่ารัก (kawaii chibi) เฉพาะ "สิ่งมีชีวิต" เท่านั้น; วัตถุ สถานที่ ปรากฏการณ์ เซลล์ อวัยวะ และองค์ประกอบรอบข้างทั้งหมดสมจริง
ตรงข้อเท็จจริง ไม่มีหน้าตา; build_prompt ตัดคำชวนให้น่ารัก (kawaii/chibi/cute/whimsical ฯลฯ) ออกจากคำบรรยายฉาก
เพราะความน่ารักถูกควบคุมจาก STYLE ส่วนสิ่งมีชีวิตเท่านั้น

v4.0: สไตล์ kawaii chibi ตามภาพตัวอย่าง + สั่งภาพเต็มขอบ (full-bleed, no border/frame/margin) เฉพาะใน prompt
(ไม่มีขั้น crop) ตัดคำว่า "cream paper may show / paper margin" ที่เคยชวนให้โมเดลวาดขอบกระดาษออก

v3.8 (phase A): IMAGE_DETAIL_LEVEL = "rich" (default) or "standard" controls how much cinematic detail
the style asks for, and how detailed the script writer's image_prompt must be (see 1_generate_script.py).
"""

_STYLE_BASE = (
    "Premium cinematic 3D documentary render, physically based materials, refined realistic surface detail, "
    "cinematic global illumination, controlled volumetric light, natural atmospheric depth, subtle lens response, "
    "solid three-dimensional forms, coherent perspective and polished feature-animation quality. Full-bleed frame. "
)
# OZONE and ORBI follow their supplied 3D character references; documentary subjects retain accurate real-world forms.
_STYLE_LIVING = (
    "OZONE and ORBI retain the exact established 3D character designs from their attached reference images. "
    "All other living things keep realistic species-specific anatomy, proportions, markings, limb counts and structure. "
)
# Nonliving subjects retain realistic forms, materials and structure in cinematic 3D rendering.
_STYLE_NONLIVING = (
    "Real-world shape, proportions, materials and connected mechanical structure, "
    "with visible thickness and distinct front and side planes. "
)
_DEPTH = {
    "rich": (
        "One directional key light with form shading, cast and contact shadows, ambient occlusion and material highlights. "
    ),
    "standard": (
        "One directional light with form shading and contact shadows. "
    ),
}
_STYLE_TAIL = "Natural perspective, coherent space, undistorted proportions."


def resolve_detail_level() -> str:
    raw = os.getenv("IMAGE_DETAIL_LEVEL", "rich").strip().lower() or "rich"
    if raw not in _DEPTH:
        print(f"WARNING: IMAGE_DETAIL_LEVEL '{raw}' ไม่ถูกต้อง (ใช้ได้: standard, rich) -> ใช้ rich")
        return "rich"
    return raw


IMAGE_DETAIL_LEVEL = resolve_detail_level()


def style_for(has_living: bool) -> str:
    """สไตล์ฐานชุดเดียว + ส่วนเฉพาะประเภทฉาก (มีชีวิต / ไม่มีชีวิต)"""
    return _STYLE_BASE + (_STYLE_LIVING if has_living else _STYLE_NONLIVING) + _DEPTH[IMAGE_DETAIL_LEVEL] + _STYLE_TAIL



# Shot variety is a suggestion; scenes starting with cross-section/macro skip it (see build_prompt).
# v5.7: แยกเป็น 2 ชุด ชุดไม่มีสิ่งมีชีวิตไม่มีคำว่า "characters" และ "eye" (กันโมเดลวาดตัวละคร/ตาในฉากวัตถุ)
SHOTS_LIVING = [
    "Use a medium shot that shows the characters' poses together with their surroundings.",
    "Use a wide establishing composition when it suits the subject.",
    "Use a low-angle viewpoint when appropriate.",
    "Use a bird's-eye viewpoint when appropriate.",
    "Use a side/profile viewpoint when appropriate.",
    "Use a detailed close-up when the subject benefits from it.",
    "Use an over-the-shoulder or three-quarter viewpoint when appropriate.",
    "Use a balanced environmental composition when useful.",
]
SHOTS_NONLIVING = [
    "Use a medium shot that shows the main subject together with its surroundings.",
    "Use a wide establishing composition when it suits the subject.",
    "Use a low-angle viewpoint when appropriate.",
    "Use a high top-down overhead viewpoint when appropriate.",  # ไม่ใช้คำว่า bird's-eye (มีคำว่า eye)
    "Use a side/profile viewpoint when appropriate.",
    "Use a detailed close-up when the subject benefits from it.",
    "Use a three-quarter viewpoint when appropriate.",
    "Use a balanced environmental composition when useful.",
]


CAMERA_GUIDANCE = {
    "wide_establishing": "Wide establishing shot, reveal the setting and spatial context.",
    "medium": "Medium shot, balance the main subject with its immediate environment.",
    "close_up": "Close-up shot, emphasize the important subject and its defining details.",
    "macro": "Extreme macro view, show accurate fine structure and texture.",
    "top_down": "Top-down overhead view, clearly show spatial arrangement and relationships.",
    "low_angle": "Low-angle view, make the subject's scale and form clear.",
    "side_profile": "Side profile view, reveal the subject's shape and directional movement.",
    "over_shoulder": "Over-the-shoulder view, guide attention from the observer toward the subject.",
    "three_quarter": "Three-quarter view, show form and depth without distorting proportions.",
}

# Keep important information clear of the subtitle band without forcing every subject
# into the same center position. Character placement rules remain authoritative.
SAFE_AREA_GUIDANCE = (
    "Vertical 9:16, main subject fully inside the frame and filling most of the frame height, faces and essential details above the lower 18% subtitle band."
)

# IDENTITY LOCK: รูปแบบที่บังคับ = บรรทัดแยก  IDENTITY LOCK: [คำอธิบายภาษาอังกฤษ]
IDENTITY_BRACKET_RE = re.compile(r"IDENTITY\s+LOCK\s*:\s*\[([^\]\n]+)\]", re.I)
# สำรอง (กรณี AI ลืมวงเล็บ): จับเฉพาะถึงท้ายบรรทัดเดียวกัน ไม่ข้ามบรรทัด
IDENTITY_LINE_RE = re.compile(r"IDENTITY\s+LOCK\s*:[ \t]*([^\n\[\]]+)", re.I)


def extract_identities(image_prompt: str) -> list[str]:
    """คืนรายการข้อความ identity ใน image_prompt (ว่าง = ไม่มี IDENTITY LOCK ที่อ่านได้)"""
    text = str(image_prompt)
    found = [m.strip() for m in IDENTITY_BRACKET_RE.findall(text)]
    if not found:
        found = [m.strip().rstrip(".") for m in IDENTITY_LINE_RE.findall(text)]
    return [f for f in found if f]


def strip_identity(image_prompt: str) -> str:
    """ตัดส่วน IDENTITY LOCK ออกจากคำอธิบายฉาก (จะใส่กลับเป็นประโยคคำสั่งแยกต่างหาก)"""
    text = IDENTITY_BRACKET_RE.sub(" ", str(image_prompt))
    text = IDENTITY_LINE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# v4.4: คำเกี่ยวกับหน้าตา/แขนขา ที่ห้ามปรากฏในฉากไม่มีสิ่งมีชีวิต (ตรวจใน 1_generate_script.py)
FACE_WORDS_RE = re.compile(
    r"\b(?:eyes?|eyelashes|cheeks?|mouths?|smil\w*|grin\w*|lips|arms?|legs?|face|faces|facial|kawaii|chibi|cute|adorable)\b",
    re.I,
)
# วลีที่เป็นคำศัพท์จริงของวัตถุ/ภูมิประเทศ/กายวิภาค ไม่ใช่หน้าตา -> ตัดออกก่อนตรวจ (heuristic)
FACE_SAFE_RE = re.compile(
    r"\b(?:"
    r"spiral arms?|galactic arms?|arms? of (?:the |a )?(?:galaxy|sea|river|crane|lever)|"
    r"(?:rock|cliff|north|south|east|west|mountain|clock|watch|coin)\s+faces?|faces? of (?:the |a )?(?:cliff|mountain|rock|clock|moon|coin|crystal|cube|dice)|"
    r"(?:river|cave|tunnel|volcano)\s+mouths?|mouths? of (?:the |a )?(?:river|cave|tunnel|volcano)|"
    r"eyes? of (?:the |a )?(?:storm|hurricane|needle|cyclone)|(?:table|chair|tripod|piano)\s+legs?|"
    r"(?:human|anatomical|muscle|bone|skeletal|upper|lower)\s+(?:arms?|legs?|face|mouth|eyes?)|"
    r"(?:arms?|legs?|face|mouth|eyes?)\s+(?:muscles?|bones?|nerves?|tissues?|sockets?|cavity|skin)"
    r")\b",
    re.I,
)


def has_face_words(text: str) -> bool:
    """True ถ้าข้อความมีคำเกี่ยวกับหน้าตา/แขนขา/kawaii (หลังตัดวลีศัพท์จริงที่ปลอดภัยออก)"""
    return bool(FACE_WORDS_RE.search(FACE_SAFE_RE.sub(" ", str(text))))


def coerce_bool(value):
    """แปลงค่าฟิลด์ has_living เป็น True/False; คืน None ถ้าไม่มี/อ่านไม่ได้ (ให้ผู้เรียกใช้ตัวสำรอง)"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("true", "yes", "y", "1"):
            return True
        if v in ("false", "no", "n", "0"):
            return False
    return None


def scene_has_living(scene: dict) -> bool:
    """ประเภทฉาก: ใช้ has_living ที่ AI ระบุ ถ้าไม่มี/ไม่ถูกต้องใช้การมี IDENTITY LOCK เป็นตัวสำรอง"""
    if scene_characters(scene):
        return True  # v4.7: ฉากที่มีตัวละครประจำถือเป็นฉากมีชีวิตเสมอ
    flag = coerce_bool(scene.get("has_living"))
    if flag is not None:
        return flag
    return bool(extract_identities(scene.get("image_prompt", "")))


# ---------------------------------------------------------------------------
# v4.7: ตัวละครประจำคลิป
# ---------------------------------------------------------------------------
CHARACTERS_ENABLED = os.getenv("CHARACTERS_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")

# ลำดับในดิกต์นี้ = ลำดับภาพอ้างอิงที่ส่งให้โมเดล (ozone ก่อน robot)
# name = ชื่อที่ AI ต้องเรียกใน image_prompt (ORBI เป็นชื่อชั่วคราว เปลี่ยนได้ที่นี่ที่เดียว)
# desc = คำอธิบายสั้นๆ ช่วยโมเดลจับตัวตน (ภาพอ้างอิงเป็นตัวบอกรูปลักษณ์หลัก จึงไม่ต้องยาว)
CHARACTERS = {
    "ozone": {
        "name": "OZONE",
        "ref": "assets/characters/ozone.png",
        "desc": "young 3D explorer with silver-white tousled hair, mint-teal highlights, blue eyes and a white, graphite and cyan suit",
    },
    "robot": {
        "name": "ORBI",
        "ref": "assets/characters/robot.png",
        "desc": "compact floating white 3D robot with a curved black display, cyan LED face and cyan side pods",
    },
}


def raw_character_items(value) -> list[str]:
    """แปลงค่าฟิลด์ characters (ลิสต์หรือสตริงคั่นจุลภาค) เป็นลิสต์ข้อความตัวพิมพ์เล็ก (ยังไม่กรองรหัสที่ไม่รู้จัก)"""
    if value is None:
        return []
    if isinstance(value, str):
        value = [v for v in re.split(r"[,\s]+", value) if v]
    if not isinstance(value, (list, tuple)):
        return [str(value).strip().lower()]
    return [str(v).strip().lower() for v in value if str(v).strip()]


def normalize_characters(value) -> list[str]:
    """รหัสตัวละครที่ถูกต้อง เรียงตาม CHARACTERS ไม่ซ้ำ; ปิดระบบ = ลิสต์ว่าง"""
    if not CHARACTERS_ENABLED:
        return []
    items = set(raw_character_items(value))
    return [cid for cid in CHARACTERS if cid in items]


def scene_characters(scene: dict) -> list[str]:
    return normalize_characters(scene.get("characters"))


# v5.2: เหลือ 2 ตำแหน่ง: hero_center (ฉากที่ 1 อยู่ใกล้กลางภาพ) และ bottom_left (ฉากอื่น: OZONE มุมซ้ายล่าง)
# v6.8.1: ตัวละครเป็นตัวประกอบทุกฉากรวมฉาก 1: เล็กกว่าวัตถุหลักเสมอ (ไม่ใช่ "ตัวใหญ่กลางภาพ")
# เดิม (v4.8-v5.1) มี left_edge/top_peek ทำให้ OZONE ลอยอยู่มุมซ้ายบนแปลกๆ จึงตัดออก; ห้ามมุมขวาล่างเพราะเป็นที่ของปุ่มแพลตฟอร์ม
# ซับไตเติลทับขาตัวละครได้ แต่ต้องไม่ปิดหน้า (bottom_left อยู่เหนือขอบล่างสุด)
PLACEMENTS = {
    "hero_center": "Hero framing: characters near the center, clearly smaller than the main subject",
    "bottom_left": "Place the characters at medium size on the left side of the scene, standing on the same ground and in the same light as the main subject, full body visible, heads around the middle of the frame",
}
PLACEMENT_ORDER = list(PLACEMENTS)  # hero_center ใช้เฉพาะฉากฮุก (ฉากที่ 1)
# v5.2: ฉากที่ไม่ใช่ฉาก 1 -> OZONE ยืนมุมซ้ายล่างบนพื้นเสมอ ส่วน ORBI วางตำแหน่งอิสระ (ลอยห่างวัตถุหลัก สีหน้าสงสัย)
OZONE_BOTTOM_LEFT = "OZONE on the left side, medium size, full body and face clearly visible, on the same ground and in the same light as the main subject"
ORBI_FREE = "Exactly one ORBI, a single ball-shaped body, hovers in mid-air close beside OZONE at shoulder height"
# v6.8.2: ฉาก 1 (hero_center) ใช้คำบอกตำแหน่งแยกตามตัวละคร เพื่อให้ ORBI ลอยเหมือนฉากอื่น
OZONE_HERO = "OZONE near the center of the frame, clearly smaller than the main subject, on the same ground and in the same light"
ORBI_HERO = "Exactly one ORBI, a single ball-shaped body, hovers in mid-air at OZONE's shoulder height, clearly smaller than the main subject"
NEVER_ZONE = "The bottom-right corner holds calm background only."
# คำที่ห้ามอยู่ใน image_prompt ของฉากที่มีตัวละคร (มุมขวาล่าง)
BOTTOM_RIGHT_RE = re.compile(
    r"\b(?:bottom|lower)[\s-]*right\b|\bright[\s-]*(?:bottom|lower)\b|\bbottom[\s-]*right[\s-]*corner\b", re.I)


def normalize_placement(value, scene_id: int = 1) -> str:
    """รหัสตำแหน่งที่ถูกต้อง; ไม่ถูกต้อง/ไม่มี -> ค่าสำรอง (ฉาก 1 = hero_center, ฉากอื่น = bottom_left)"""
    v = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if v in PLACEMENTS and (v != "hero_center" or int(scene_id) == 1):
        return v
    return "hero_center" if int(scene_id) == 1 else "bottom_left"


def character_instruction(ids: list[str], placement: str = "hero_center") -> str:
    """ประโยคกำกับให้โมเดลใช้ตัวละครจากภาพอ้างอิงที่แนบ (เรียงตาม ids ตรงกับลำดับภาพที่ส่งจริง)
    hero_center: ตัวละครอยู่ใกล้กลางภาพแต่เป็นตัวประกอบ เล็กกว่าวัตถุหลัก; bottom_left: OZONE มุมซ้ายล่าง (ยืนบนพื้น) ส่วน ORBI ตำแหน่งอิสระ"""
    if not ids:
        return ""
    ordinals = ["first", "second", "third", "fourth"]
    parts = [
        f"{ordinals[i]} image is {CHARACTERS[cid]['name']}, {CHARACTERS[cid]['desc']}"
        for i, cid in enumerate(ids)
    ]
    head = (
        "Use attached images only as character identity references: "
        + "; ".join(parts)
        + ". Preserve recognizable designs, signature colors and proportions while freely adapting pose, expression and action to the scene. "
        "Show each selected character once, naturally integrated into the scene; do not copy reference layouts or pose lineups. "
        "Give each character a distinct action silhouette. Keep the main subject largest and fully visible. "
    )
    if placement == "bottom_left":
        pos = []
        if "ozone" in ids:
            pos.append(OZONE_BOTTOM_LEFT)
        if "robot" in ids:
            pos.append(ORBI_FREE)
        place = ". ".join(pos)
    else:
        pos = []
        if "ozone" in ids:
            pos.append(OZONE_HERO)
        if "robot" in ids:
            pos.append(ORBI_HERO)
        place = ". ".join(pos)
    return head + place + ". " + NEVER_ZONE


# v4.2: คำที่ทำให้โมเดลภาพเติมความน่ารัก/หน้าตาให้ของทุกอย่าง -> ตัดออกจากคำบรรยายฉากและ IDENTITY LOCK
# (ความน่ารักของสิ่งมีชีวิตมาจาก STYLE ส่วน _STYLE_LIVING อยู่แล้ว)
MAX_PROMPT_CHARS = int(os.getenv("IMAGE_PROMPT_MAX_CHARS", "3200"))
CUTE_WORDS_RE = re.compile(
    r"\b(?:kawaii|chibi|cute|cutest|adorable|whimsical(?:ly)?|charming(?:ly)?|delightful(?:ly)?|playful(?:ly)?|friendly|anthropomorphic|personified)\b[,]?\s*",
    re.I,
)


def strip_cute_words(text: str) -> str:
    cleaned = CUTE_WORDS_RE.sub("", str(text))
    cleaned = re.sub(r"\bin\s+(?:a\s+)?(?:pastel\s+)?(?:style\s+)?watercolor\.?$", "", cleaned.strip(), flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()



# v7.3: Dynamic Character Behavior + v6.7 Scene Visual Intent — explicit scene fields take priority; narration provides a safe fallback.
VISUAL_INTENTS = {
    "object_focus": "Object Focus: isolate the exact main object and show its defining real-world shape and details.",
    "scientific_illustration": "Scientific Illustration: explain the scientific concept with accurate structures and relationships, every part factually grounded.",
    "cross_section": "Cross-section: reveal the relevant internal layers or structures with clear boundaries and scientifically plausible proportions.",
    "process_visualization": "Process Visualization: show the specific action or transformation described, with a clear before/after state or directional sequence.",
    "scale_comparison": "Scale Comparison: show the compared subjects at a truthful relative scale.",
    "environmental_context": "Environmental Context: show the real setting that explains where or under what conditions the subject exists.",
}
VISUAL_INTENT_ALIASES = {
    "object": "object_focus", "object_focus": "object_focus",
    "scientific": "scientific_illustration", "scientific_illustration": "scientific_illustration",
    "cross_section": "cross_section", "cutaway": "cross_section",
    "process": "process_visualization", "process_visualization": "process_visualization",
    "scale": "scale_comparison", "scale_comparison": "scale_comparison",
    "environment": "environmental_context", "environmental_context": "environmental_context",
}

def infer_visual_intent(scene: dict) -> str:
    """Choose a scene treatment from explicit metadata, then narration/image description."""
    explicit = str(scene.get("visual_intent", "")).strip().lower().replace("-", "_").replace(" ", "_")
    if explicit in VISUAL_INTENT_ALIASES:
        return VISUAL_INTENT_ALIASES[explicit]
    text = " ".join(str(scene.get(k, "")) for k in ("narration", "voiceover", "text", "image_prompt")).lower()
    if any(k in text for k in ("ตัดขวาง", "ภายใน", "ชั้นเนื้อเยื่อ", "alveoli", "cross-section", "cross section", "inside the")):
        return "cross_section"
    if any(k in text for k in ("เปลี่ยนสถานะ", "กระบวนการ", "หมุน", "ไหล", "เกิดขึ้น", "ระเหย", "แปรสภาพ", "process", "transforms", "flows", "rotates")):
        return "process_visualization"
    if any(k in text for k in ("เปรียบเทียบ", "ใหญ่กว่า", "เล็กกว่า", "ขนาด", "เท่าของ", "compare", "scale")):
        return "scale_comparison"
    if any(k in text for k in ("บรรยากาศ", "ระบบนิเวศ", "สภาพแวดล้อม", "บนโลก", "ในอวกาศ", "atmosphere", "habitat", "environment")):
        return "environmental_context"
    if any(k in text for k in ("โมเลกุล", "อะตอม", "แรง", "พลังงาน", "เซลล์", "โครงสร้าง", "molecule", "atom", "cell", "structure")):
        return "scientific_illustration"
    return "object_focus"

THAI_RE = re.compile(r"[\u0E00-\u0E7F]")


def english_field(value, name: str = "", scene_id=None) -> str:
    """ฟิลด์ที่ส่งเข้าโมเดลภาพต้องเป็นอังกฤษ: ข้อความที่มีอักษรไทยถูกทิ้งพร้อม WARNING (ไม่ปนไทย-อังกฤษใน prompt)"""
    text = re.sub(r"\s+", " ", str(value or "")).strip().rstrip(".")
    if text and THAI_RE.search(text):
        print(f"WARNING: ฉาก {scene_id} ฟิลด์ {name} เป็นภาษาไทย -> ไม่ส่งเข้า prompt ภาพ (ต้องเป็นอังกฤษ)")
        return ""
    return text


def build_prompt(scene: dict) -> str:
    """Build a prioritized prompt: never truncate the scene facts or identity lock."""
    raw_desc = str(scene.get("image_prompt", "")).strip()
    has_living = scene_has_living(scene)
    identities = [strip_cute_words(i) for i in extract_identities(raw_desc)]
    identities = [i for i in identities if i]
    scene_desc = strip_identity(raw_desc).rstrip(".") if identities else re.sub(r"\s+", " ", raw_desc).rstrip(".")
    scene_desc = strip_cute_words(scene_desc)

    identity_instruction = ""
    if identities:
        identity_instruction = (
            "IDENTITY: " + "; ".join(identities)
            + ". Preserve exact species, shape, anatomy, proportions, colors and markings."
        )
    char_ids = scene_characters(scene)
    char_instruction = character_instruction(
        char_ids, normalize_placement(scene.get("placement"), scene.get("id", 1))
    )
    style = style_for(has_living)
    visual_intent = infer_visual_intent(scene)
    intent_instruction = VISUAL_INTENTS[visual_intent]
    sid = scene.get("id")
    main_subject = english_field(scene.get("main_subject", ""), "main_subject", sid)
    visual_action = english_field(scene.get("visual_action", ""), "visual_action", sid)
    must_show = scene.get("must_show", [])
    if isinstance(must_show, str):
        must_show = [must_show]
    must_show = [english_field(x, "must_show", sid) for x in must_show][:4] if isinstance(must_show, (list, tuple)) else []
    must_show = [x for x in must_show if x]
    angle = str(scene.get("camera_angle", "medium")).strip().lower()
    camera_instruction = CAMERA_GUIDANCE.get(angle, CAMERA_GUIDANCE["medium"])
    mood = strip_cute_words(english_field(scene.get("color_mood", ""), "color_mood", sid))
    continuity = strip_cute_words(english_field(scene.get("visual_continuity", ""), "visual_continuity", sid))
    character_action = strip_cute_words(english_field(scene.get("character_action", ""), "character_action", sid)) if char_ids else ""
    # v6.8.2: ท่าทางตัวละครมาจาก character_action เสมอ; ถ้า AI ไม่ให้มา ใช้คำสั่งสำรองให้ทำกิจกรรมกับวัตถุหลัก
    if char_ids:
        if character_action:
            char_action_instruction = (
                f"Render this exact readable character pose/reaction: {character_action}. "
                "Make torso lean, limb placement, stance and facial expression unmistakable. "
                "ORBI needs a distinct tilt/rotation/hover movement and cyan screen expression, not a static hover. "
                "Show cold/heat/wind/rain/force reactions and cues (shiver, sweat, brace, shield, recoil, vapor, splashes) only when supported and plausible."
            )
        else:
            char_action_instruction = (
                "Create a dynamic, readable full-body OZONE pose with matching expression and scene interaction; "
                "give ORBI a distinct hover movement/tilt/rotation and meaningful cyan screen expression. "
                "Avoid static standing, generic smiling or merely looking."
            )
    else:
        char_action_instruction = ""
    # v7.1: image-generation prompt deliberately contains no policy about lettering or symbols.
    # Mandatory information is never shortened. Style (dimension + lighting) is one merged block.
    # Optional guidance is appended in descending priority and omitted first when the prompt budget is reached.
    mandatory = [
        f"Scene: {scene_desc}.",
        f"Visual intent: {intent_instruction}",
        f"Main subject: {main_subject}." if main_subject else "",
        f"Required visible action: {visual_action}." if visual_action else "",
        "Essential visible elements: " + "; ".join(must_show) + "." if must_show else "",
        identity_instruction,
        char_instruction,
        char_action_instruction,
        camera_instruction,
        style,
        SAFE_AREA_GUIDANCE,
    ]
    prompt = re.sub(r"\s+", " ", " ".join(x for x in mandatory if x)).strip()
    optional_guidance = [
        f"Color mood: {mood}." if mood else "",
        f"Continuity: {continuity}." if continuity else "",
    ]
    for optional in optional_guidance:
        if not optional:
            continue
        candidate = f"{prompt} {optional}".strip()
        if len(candidate) <= MAX_PROMPT_CHARS:
            prompt = candidate
    if len(prompt) > MAX_PROMPT_CHARS:
        print(
            f"WARNING: prompt ฉาก {scene.get('id')} ยาว {len(prompt)} ตัวอักษร "
            f"เกิน {MAX_PROMPT_CHARS}; คงข้อมูลฉาก/IDENTITY LOCK ไว้ครบ ไม่ตัดเนื้อหาสำคัญ"
        )
    return prompt
