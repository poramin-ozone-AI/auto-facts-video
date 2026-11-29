import os
import re

"""Style and scene prompt builder for storybook watercolor illustrations.

v4.7: ตัวละครประจำคลิป 2 ตัว (OZONE เด็กชายนักสำรวจ + ORBI หุ่นยนต์ลอยตัวคู่ใจ)
  - รูปลักษณ์มาจาก "ภาพอ้างอิง" (assets/characters/*.png ส่งเข้า FLUX.2 klein ผ่าน input_image_N) + ข้อความอธิบายสั้นๆ ใน CHARACTERS
    AI เขียนบทไม่ต้องบรรยายหน้าตา/ชุดของตัวละคร เขียนเฉพาะท่าทาง สีหน้า และตำแหน่งตามเนื้อหา (ระบบใส่รูปลักษณ์ให้เอง)
  - ฟิลด์ characters ต่อฉาก = ["ozone","robot"] (ว่าง = ไม่มีตัวละคร ไม่ส่งภาพอ้างอิง) ฉากที่มีตัวละครถือเป็น has_living = true เสมอ
  - ลำดับภาพอ้างอิงที่ส่ง = ลำดับใน CHARACTERS (ozone ก่อน robot) และประโยคใน prompt อ้างว่า "first/second attached image"
    ตามภาพที่ส่งจริงของฉากนั้น (ไม่ผูกกับเลข 0/1 ของ input_image_N)
  - ปิดทั้งระบบด้วย CHARACTERS_ENABLED=0

v5.7: ใช้สีน้ำพาสเทลกับรูปร่างจริงทั้งฉากมีชีวิตและไม่มีชีวิต ฉากทุกฉากจึงดูเป็นภาพชุดเดียวกัน
  - สิ่งมีชีวิต = kawaii chibi (มีหน้าตา) ตามเดิม
  - ฉากไม่มีชีวิตรักษารูปร่าง วัสดุ และโครงสร้างจริง ใช้สีน้ำพาสเทลเป็นสไตล์การวาด
  - ประเภทฉากมาจากฟิลด์ has_living ที่ AI ระบุต่อฉาก; ถ้าไม่มี/ไม่ถูกต้องใช้ IDENTITY LOCK เป็นตัวสำรอง
  - ฉากมีชีวิต: OZONE/ORBI คงดีไซน์ chibi; สิ่งมีชีวิตอื่นและวัตถุรอบข้างรักษารูปร่างจริง
  - มุมกล้องแยก 2 ชุด (SHOTS_LIVING / SHOTS_NONLIVING) ชุดไม่มีชีวิตไม่มีคำว่า "characters"

v4.3: แยกสไตล์ตามฉาก (style_for) ฉากไม่มีสิ่งมีชีวิตไม่มีคำว่า eyes/kawaii เลย แก้ปัญหาสมองมีลูกตา

v4.2: น่ารัก (kawaii chibi) เฉพาะ "สิ่งมีชีวิต" เท่านั้น; วัตถุ สถานที่ ปรากฏการณ์ เซลล์ อวัยวะ และองค์ประกอบรอบข้างทั้งหมดสมจริง
ตรงข้อเท็จจริง ไม่มีหน้าตา; build_prompt ตัดคำชวนให้น่ารัก (kawaii/chibi/cute/whimsical ฯลฯ) ออกจากคำบรรยายฉาก
เพราะความน่ารักถูกควบคุมจาก STYLE ส่วนสิ่งมีชีวิตเท่านั้น

v4.0: สไตล์ kawaii chibi ตามภาพตัวอย่าง + สั่งภาพเต็มขอบ (full-bleed, no border/frame/margin) เฉพาะใน prompt
(ไม่มีขั้น crop) ตัดคำว่า "cream paper may show / paper margin" ที่เคยชวนให้โมเดลวาดขอบกระดาษออก

v3.8 (phase A): IMAGE_DETAIL_LEVEL = "rich" (default) or "standard" controls how much storybook detail
the style asks for, and how detailed the script writer's image_prompt must be (see 1_generate_script.py).
"""

_STYLE_BASE = (
    "Pastel watercolor storybook art, delicate dark-brown ink lines, translucent washes, "
    "subtle paper grain, soft light, full-bleed canvas. "
)
# OZONE/ORBI retain their chibi designs; other living things and surrounding objects keep real forms.
_STYLE_LIVING = (
    "OZONE and ORBI retain their chibi designs. All other living things keep realistic species-specific "
    "anatomy, proportions, markings and limb counts; surrounding objects keep their true shapes and structure. "
)
# Nonliving subjects retain realistic forms, materials and structure; watercolor is the rendering medium.
_STYLE_NONLIVING = (
    "Render the subject with realistic real-world shapes, proportions, materials and structure, "
    "faithfully simplified without distortion in soft pastel watercolor. "
)
_DEPTH = {
    "rich": "One clear focal point with a simple supporting background and soft depth. ",
    "standard": "Simple uncluttered composition, one clear focal point, a single calm background that fills the canvas. ",
}
_STYLE_TAIL = "Soft light."


def resolve_detail_level() -> str:
    raw = os.getenv("IMAGE_DETAIL_LEVEL", "standard").strip().lower() or "standard"
    if raw not in _DEPTH:
        print(f"WARNING: IMAGE_DETAIL_LEVEL '{raw}' ไม่ถูกต้อง (ใช้ได้: standard, rich) -> ใช้ standard")
        return "standard"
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
        "desc": "a chibi boy with silver-white hair fading to mint green and a white and green space jacket",
    },
    "robot": {
        "name": "ORBI",
        "ref": "assets/characters/robot.png",
        "desc": "a small round white floating robot with a black screen face and green glowing details",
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


# v5.2: เหลือ 2 ตำแหน่ง: hero_center (ฉากที่ 1 ตัวใหญ่กลางภาพ คุยกับคนดูตอนเปิด HOOK) และ bottom_left (ฉากอื่น: OZONE มุมซ้ายล่างตัวเล็ก)
# เดิม (v4.8-v5.1) มี left_edge/top_peek ทำให้ OZONE ลอยอยู่มุมซ้ายบนแปลกๆ จึงตัดออก; ห้ามมุมขวาล่างเพราะเป็นที่ของปุ่มแพลตฟอร์ม
# ซับไตเติลทับขาตัวละครได้ แต่ต้องไม่ปิดหน้า (bottom_left อยู่เหนือขอบล่างสุด)
PLACEMENTS = {
    "hero_center": "Hero framing: the characters are large, close to the camera and centered, faces clearly visible",
    "bottom_left": "Place the characters at medium size on the left side of the scene, standing on the same ground and in the same light as the main subject, full body visible, heads around the middle of the frame",
}
PLACEMENT_ORDER = list(PLACEMENTS)  # hero_center ใช้เฉพาะฉากฮุก (ฉากที่ 1)
# v5.2: ฉากที่ไม่ใช่ฉาก 1 -> OZONE ยืนมุมซ้ายล่างบนพื้นเสมอ ส่วน ORBI วางตำแหน่งอิสระ (ลอยห่างวัตถุหลัก สีหน้าสงสัย)
OZONE_BOTTOM_LEFT = "OZONE stands on the ground at the left, medium size, full body, face clearly visible, looking toward the main subject"
ORBI_FREE = "Exactly one ORBI floats close beside OZONE at shoulder height, looking toward the main subject"
NEVER_ZONE = "nothing important in the bottom-right corner"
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
    hero_center: ตัวละครทุกตัวตัวใหญ่กลางภาพ; bottom_left: OZONE มุมซ้ายล่าง (ยืนบนพื้น) ส่วน ORBI ตำแหน่งอิสระ"""
    if not ids:
        return ""
    ordinals = ["first", "second", "third", "fourth"]
    parts = [
        f"the {ordinals[i]} attached reference image shows {CHARACTERS[cid]['name']}, {CHARACTERS[cid]['desc']}"
        for i, cid in enumerate(ids)
    ]
    head = (
        "Draw the recurring characters exactly as in the attached reference images (same design, colors, outfit): "
        + "; ".join(parts)
        + ". Use only the characters, not the reference backgrounds: paint the scene's own background and ground behind them. "
        "Each character appears exactly once. Pose and expression follow the scene. "
    )
    if placement == "bottom_left":
        pos = []
        if "ozone" in ids:
            pos.append(OZONE_BOTTOM_LEFT)
        if "robot" in ids:
            pos.append(ORBI_FREE)
        place = ". ".join(pos)
    else:
        place = PLACEMENTS["hero_center"]
    return head + place + ", " + NEVER_ZONE + "."


# v4.2: คำที่ทำให้โมเดลภาพเติมความน่ารัก/หน้าตาให้ของทุกอย่าง -> ตัดออกจากคำบรรยายฉากและ IDENTITY LOCK
# (ความน่ารักของสิ่งมีชีวิตมาจาก STYLE ส่วน _STYLE_LIVING อยู่แล้ว)
MAX_PROMPT_CHARS = int(os.getenv("IMAGE_PROMPT_MAX_CHARS", "2000"))
CUTE_WORDS_RE = re.compile(
    r"\b(?:kawaii|chibi|cute|cutest|adorable|whimsical(?:ly)?|charming(?:ly)?|delightful(?:ly)?|playful(?:ly)?|friendly|anthropomorphic|personified)\b[,]?\s*",
    re.I,
)


def strip_cute_words(text: str) -> str:
    cleaned = CUTE_WORDS_RE.sub("", str(text))
    cleaned = re.sub(r"\bin\s+(?:a\s+)?(?:pastel\s+)?(?:style\s+)?watercolor\.?$", "", cleaned.strip(), flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()


def build_prompt(scene: dict) -> str:
    """Build a compact prompt; preserve scene facts, identity and watercolor style within the limit."""
    raw_desc = str(scene.get("image_prompt", "")).strip()
    has_living = scene_has_living(scene)
    identities = [strip_cute_words(i) for i in extract_identities(raw_desc)]
    identities = [i for i in identities if i]
    scene_desc = strip_identity(raw_desc).rstrip(".") if identities else re.sub(r"\\s+", " ", raw_desc).rstrip(".")
    scene_desc = strip_cute_words(scene_desc)

    if re.match(r"(cross-section|close-up macro)", scene_desc, re.I):
        shot = "Full-bleed composition extending to all canvas edges."
    elif str(scene.get("camera_angle", "")).strip().lower() in CAMERA_GUIDANCE:
        # Explicit semantic camera choice replaces the legacy Scene-ID rotation.
        shot = ""
    else:
        # Backward compatibility for older script.json files without camera_angle.
        shots = SHOTS_LIVING if has_living else SHOTS_NONLIVING
        shot = shots[max(0, int(scene.get("id", 1)) - 1) % len(shots)]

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
    angle = str(scene.get("camera_angle", "medium")).strip().lower()
    camera_instruction = CAMERA_GUIDANCE.get(angle, CAMERA_GUIDANCE["medium"])
    mood = strip_cute_words(str(scene.get("color_mood", "")).strip())
    continuity = strip_cute_words(str(scene.get("visual_continuity", "")).strip())
    character_action = strip_cute_words(str(scene.get("character_action", "")).strip()) if char_ids else ""
    # Keep generated mood and continuity concise; these are visual cues, not permission to add new facts.
    visual_guidance = " ".join(x for x in [
        camera_instruction,
        f"Color mood: {mood}." if mood else "",
        f"Continuity: {continuity}." if continuity else "",
        f"Character action: {character_action}." if character_action else "",
    ] if x)

    # Scene, identity, character references and style are retained; camera guidance is optional.
    fixed_parts = [char_instruction, identity_instruction, style, visual_guidance]
    fixed_len = len(" ".join(x for x in fixed_parts if x))
    scene_prefix, scene_suffix = "Scene: ", ". "
    available_scene = MAX_PROMPT_CHARS - fixed_len - len(scene_prefix) - len(scene_suffix)
    if available_scene < 80:
        print(
            f"WARNING: prompt ฉาก {scene.get('id')} มีคำสั่งคงที่ {fixed_len} ตัวอักษร "
            f"เหลือพื้นที่ฉากเพียง {max(0, available_scene)} ตัวอักษร"
        )
        available_scene = max(0, available_scene)
    if len(scene_desc) > available_scene:
        shortened = scene_desc[:available_scene].rsplit(" ", 1)[0].rstrip(" ,;:-")
        if shortened:
            scene_desc = shortened
        print(
            f"WARNING: image_prompt ฉาก {scene.get('id')} ถูกย่อคำบรรยายฉาก "
            f"เพื่อรักษาคำสั่งตัวละครและสไตล์ (เพดาน {MAX_PROMPT_CHARS} ตัวอักษร)"
        )

    parts = [f"{scene_prefix}{scene_desc}{scene_suffix}", char_instruction, identity_instruction, style, visual_guidance]
    prompt = re.sub(r"\\s+", " ", " ".join(part for part in parts if part)).strip()
    if len(prompt) + len(shot) + 1 <= MAX_PROMPT_CHARS:
        prompt = f"{prompt} {shot}".strip()
    if len(prompt) > MAX_PROMPT_CHARS:
        print(
            f"WARNING: prompt ฉาก {scene.get('id')} ยาว {len(prompt)} ตัวอักษร "
            f"เกิน {MAX_PROMPT_CHARS}; ตรวจ output/images/prompt_NN.txt"
        )
    return prompt
