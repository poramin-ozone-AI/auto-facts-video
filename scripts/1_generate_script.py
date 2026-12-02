"""ขั้น 1: สร้างบทความรู้แปลกๆ + แบ่งฉาก -> output/script.json (v7.3 Dynamic Character Behavior)

ผู้ให้บริการ: Gemini (หลัก, ลองหลายรุ่นตามลำดับ) -> Groq (สำรอง) ทั้งคู่มี free tier
Secrets: GEMINI_API_KEY (จำเป็น), GROQ_API_KEY (แนะนำเป็นตัวสำรอง)
ตัวแปร env ที่ปรับได้:
  - GEMINI_MODEL            (ค่าเริ่มต้น: gemini-3.8-flash)
  - GEMINI_FALLBACK_MODELS  (ค่าเริ่มต้น: gemini-3.6-flash,gemini-3.5-flash-lite  คั่นด้วยจุลภาค)
  - GROQ_MODEL              (ค่าเริ่มต้น: openai/gpt-oss-120b)
  - CHARACTERS_ENABLED      (ค่าเริ่มต้น: 1; v4.7) เปิด/ปิดตัวละครประจำคลิป OZONE + ORBI (ปิด = ไม่ขอฟิลด์ characters และไม่ส่งภาพอ้างอิง)
  - การแบ่งฉาก: ให้ AI วิเคราะห์จำนวนและจังหวะจากเนื้อหา โดยใช้เวลาประมาณ 3 วินาทีต่อฉากเป็นเพียงแนวทาง ไม่ใช่ข้อกำหนดตายตัว
  - HOOK_MAX_CHARS        (ค่าเริ่มต้น: 60; v6.5) ความยาวสูงสุดของ HOOK ที่บอกใน prompt (ไม่มีการตรวจบังคับด้าน HOOK)
  - IMAGE_DETAIL_LEVEL      (ค่าเริ่มต้น: standard; ใช้ rich ถ้าต้องการรายละเอียดมากขึ้น) กำหนดความละเอียดของ image_prompt และสไตล์ภาพ
  - SUBTITLES_ENABLED / SUBTITLE_KEYWORDS_ENABLED  (ค่าเริ่มต้น 1/1; ปิดอย่างใดอย่างหนึ่ง = ไม่ขอ keywords สำหรับซับสีเหลืองจาก AI)
  - GEMINI_MAX_OUTPUT_TOKENS / GROQ_MAX_TOKENS  (ค่าเริ่มต้น: 16384 / 6000) เพดานโทเคนคำตอบ กัน JSON ถูกตัด

v6.4: คุมคุณภาพด้วย Prompt; ตรวจซ้ำเฉพาะหัวข้อกับประวัติ 60 เรื่องล่าสุดและขอ AI เปลี่ยนหัวข้อเมื่อซ้ำ
  ไม่ตรวจ/ไม่บล็อกคุณภาพด้านอื่น ผู้ใช้ตรวจคลิปเองก่อนโพสต์

หมายเหตุ: สคริปต์นี้ไม่บันทึกหัวข้อลง topics_history.txt อีกต่อไป
ระบบจะบันทึกหลังเรนเดอร์คลิปสำเร็จแล้วเท่านั้น (scripts/5_save_history.py)
"""
import datetime
import difflib
import json
import os
import pathlib
import re
import sys
import time
import unicodedata
import requests

from style import (
    CHARACTERS, CHARACTERS_ENABLED, normalize_placement, IMAGE_DETAIL_LEVEL, coerce_bool, extract_identities,
    normalize_characters,
)
from subtitles import KEYWORDS_ENABLED

OUT = pathlib.Path("output")
OUT.mkdir(exist_ok=True)
HISTORY = OUT / "topics_history.txt"

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACKS = [
    m.strip()
    for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(",")
    if m.strip()
]
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# ความยาวบทพากย์ไม่มีเกณฑ์ตัวอักษรตายตัว; ควบคุมระยะเวลาจริงหลังสร้างเสียงในขั้น 2
HOOK_MAX_CHARS = int(os.getenv("HOOK_MAX_CHARS", "60"))  # v6.5: ความยาวสูงสุดของ HOOK ทั้งหมด
# เพดานโทเคนคำตอบ (v3.8: image_prompt ยาวขึ้น) Gemini นับโทเคนที่ "คิด" รวมด้วย จึงตั้งสูงไว้ก่อน
GEMINI_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "16384"))
# Groq ฟรีจำกัดโทเคน/นาทีต่ำ (~8K รวม prompt) จึงไม่ยกเพดานเกิน 6000 โดยอัตโนมัติ
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "6000"))
# v5.9: จำนวนฉากเป็นแนวทาง ไม่ใช่เงื่อนไขตัดสินบท; คง env เดิมไว้เพื่อความเข้ากันได้

# รายการ camera_angle ที่อนุญาตสำหรับ Prompt และค่าเริ่มต้นเมื่อข้อมูลผิดรูปแบบ
VALID_ANGLES = {"wide_establishing", "medium", "close_up", "macro", "top_down", "low_angle", "side_profile", "over_shoulder", "three_quarter"}

KEYWORD_MAX_CHARS = 12
KEYWORD_STOPWORDS = {"และ", "แต่", "ที่", "ซึ่ง", "เพราะ", "หรือ", "ก็", "จึง", "เมื่อ", "ใน", "ของ", "คือ", "เป็น", "มี", "จะ", "ได้", "ไม่"}


def keyword_prompt_parts() -> tuple[str, str]:
    """คืน (บรรทัดกฎ keywords, ฟิลด์ใน JSON ตัวอย่าง) ว่างทั้งคู่ถ้าปิดซับสีเหลือง"""
    if not KEYWORDS_ENABLED:
        return "", ""
    rule = (
        f"- ทุกฉากใส่ keywords เป็นลิสต์ 1-2 คำที่เป็นคำสำคัญของฉากนั้น (ชื่อเฉพาะ ตัวเลข สิ่งที่น่าทึ่ง) เพื่อทำสีเน้นในซับ "
        f"ต้องคัดลอกจาก narration ของฉากนั้นตรงตัวทุกตัวอักษร ยาวไม่เกิน {KEYWORD_MAX_CHARS} ตัวอักษร "
        "ห้ามใช้คำทั่วไปอย่าง และ แต่ ที่ เป็น มี ได้\n"
    )
    return rule, ' "keywords": ["คำสำคัญ"],'


def character_prompt_parts() -> tuple[str, str]:
    """Return concise character direction and the compatible JSON fields."""
    if not CHARACTERS_ENABLED:
        return "", ""
    o, r = CHARACTERS["ozone"]["name"], CHARACTERS["robot"]["name"]
    rule = (
        f"- Characters: {o} (young space explorer) and {r} (compact floating AI robot). Their attached references define their appearance.\\n"
        "- Use characters when their visible reaction, demonstration, interaction or scale reference adds value; keep [] when they would distract from an essential scientific structure. When present, make behavior visually specific and unmistakable.\\n"
        f"- Name them exactly {o} and {r} in image_prompt. References define identity, not pose: vary posture, limb position, facial expression and action while preserving recognizable design, signature colors and proportions.\\n"
        f"- For {o}, describe a readable full-body pose, a specific facial expression and purposeful interaction with the subject/environment (brace against wind, hunch and shiver, wipe sweat, shield eyes, recoil, crouch, climb, balance, inspect or celebrate).\\n"
        f"- For {r}, describe a distinct complementary action using hover height, tilt, rotation, direction and distance plus a cyan screen expression. Do not merely say it hovers nearby.\\n"
        "- Set character_action as 1–3 concise English clauses: OZONE body pose/action + expression; ORBI distinct movement/reaction when present; and physical/environmental interaction. Make it observable in one still frame.\\n"
        "- React to conditions supported by narration: cold = huddle/shiver/rub arms; heat = sweat/fan/squint/seek shade; wind = lean/brace; rain = shield/shelter; force = brace/stumble/grip; danger = recoil/protect; discovery = lean in/point/inspect. Never invent weather or temperature.\\n"
        "- Vary actions across consecutive scenes; avoid repeating standing, smiling, pointing or generic looking. Prefer a different action verb, pose silhouette and emotional beat in each scene. Narration remains the sole voice.\\n"
        f"- When present, use placement: scene 1 = hero_center, with characters smaller than the main subject; later scenes = bottom_left, with {o} on the same ground and {r} hovering nearby. Keep the main subject fully readable.\\n"
    )
    return rule, ' "characters": ["ozone", "robot"], "placement": "hero_center",'


def image_rules() -> str:
    """Compact, positive image-direction rules for the selected detail level."""
    common = (
        "- image_prompt: 1–2 English sentences, usually 250–450 characters; begin with the subject, visible action and setting. "
        "Describe the most important visual information first. Use positive, concrete visual language.\\n"
        "- Build one clear focal point with a simple setting and a restrained palette. Add supporting elements only when they explain the narration.\\n"
        "- Match the narration precisely: subject, action, quantity, scale, proportions, color, position and physical state. "
        "Show relationships explicitly when the narration describes connected parts or multiple locations.\\n"
        "- Render real-world subjects with accurate shape, structure, layers, materials and proportions. For cutaways, arrange internal layers in a plausible order with clear boundaries.\\n"
        "- Translate abstract ideas into one immediately readable physical visualization grounded in the narration.\\n"
        "- Compose for vertical 9:16. Keep the main subject prominent and essential details above the lower 18% subtitle area.\\n"
        "- Choose camera_angle for the information being explained: wide_establishing for context, close_up/macro for detail, top_down for layout, side_profile for shape, low_angle for scale, three_quarter for depth.\\n"
        "- Use directional lighting, form shading, contact shadows and material highlights to make volume readable. Keep the visual style coherent across the clip.\\n"
        "- Show the subject or event being discussed directly. Select visual_intent from object_focus, scientific_illustration, cross_section, process_visualization, scale_comparison or environmental_context.\\n"
        "- Set main_subject to one clear subject, visual_action to the visible action, and must_show to 1–4 essential visual details. Keep all image-facing fields in English.\\n"
        "- For internal or microscopic subjects, use a scientifically plausible cross-section or macro view with the relevant structure clearly visible.\\n"
        "- Set has_living accurately. Apply stylized character treatment only to OZONE and ORBI; all other subjects retain their real-world anatomy and form.\\n"
    )
    if IMAGE_DETAIL_LEVEL == "rich":
        detail = (
            "- Use foreground, middle ground, background and atmospheric depth selectively when they strengthen the scene. "
            "Give each important element enough space to remain readable.\\n"
        )
    else:
        detail = "- Prioritize the subject, its action and the minimum setting needed to explain it.\\n"
    tail = (
        "- For a subject recurring across scenes, add a separate final line: `IDENTITY LOCK: [specific English description]`. "
        "Repeat the description exactly in every scene; vary only pose, action, camera and environment. "
        "Describe nonliving subjects by shape, color, material and pattern. Make each scene prompt independently understandable.\\n"
    )
    return common + detail + tail


# แผนสัดส่วนเนื้อหา 20 คลิป: ความรู้ 10, Mystery/Storytelling 6,
# Viral Entertainment 3, Humor/เบาสมอง 1 = 50/30/15/5
# ใช้รอบวัน UTC แบบ deterministic ไม่ต้องเก็บ state เพิ่ม และไม่เรียก API เพิ่ม
CONTENT_PILLAR_CYCLE = (
    "สารคดีและความรู้", "Mystery & Storytelling", "สารคดีและความรู้",
    "Viral Entertainment", "สารคดีและความรู้", "Mystery & Storytelling",
    "สารคดีและความรู้", "Mystery & Storytelling", "สารคดีและความรู้",
    "Viral Entertainment", "สารคดีและความรู้", "Mystery & Storytelling",
    "สารคดีและความรู้", "Mystery & Storytelling", "สารคดีและความรู้",
    "Viral Entertainment", "สารคดีและความรู้", "Mystery & Storytelling",
    "สารคดีและความรู้", "ความบันเทิงและอารมณ์ขัน",
)

# หมวดย่อยตามเสาหลัก ช่วยให้เนื้อหาหลากหลายแต่ยังสอดคล้องกับตัวตนช่อง
CONTENT_CATEGORIES = {
    "สารคดีและความรู้": [
        "ร่างกายมนุษย์และสุขภาพ", "อวกาศและดาราศาสตร์", "สัตว์",
        "ประวัติศาสตร์และอารยธรรม", "จิตวิทยาและสมอง",
        "ธรรมชาติ พืช และโลกของเรา", "ฟิสิกส์ เคมี และสิ่งประดิษฐ์",
        "ทะเลและมหาสมุทร",
    ],
    "Mystery & Storytelling": [
        "ปริศนาจากเหตุการณ์จริงและการค้นพบ", "กลไกที่ซ่อนอยู่เบื้องหลังสิ่งธรรมดา",
        "ประวัติศาสตร์ลึกลับที่มีหลักฐาน", "ปรากฏการณ์ธรรมชาติที่ยังมีคำถาม",
        "สิ่งมีชีวิตและสถานที่ที่ชวนค้นหา",
    ],
    "Viral Entertainment": [
        "What If ที่อธิบายด้วยหลักวิทยาศาสตร์", "ความเข้าใจผิดที่น่าประหลาดใจ",
        "การเปรียบเทียบสุดขั้วที่มีข้อมูลรองรับ",
        "การทดลองหรือปรากฏการณ์ที่ดูไม่น่าเป็นไปได้แต่เกิดขึ้นจริง",
    ],
    "ความบันเทิงและอารมณ์ขัน": [
        "พฤติกรรมสัตว์ที่ชวนอมยิ้ม", "ข้อเท็จจริงแปลกและขำขันในชีวิตประจำวัน",
        "เรื่องจริงชวนทึ่งที่เล่าอย่างเบาสมอง",
    ],
}

# ชื่อเดิมคงไว้เพื่อความเข้ากันได้กับสคริปต์/การทดสอบที่อาจ import หมวดเดิม
CATEGORIES = CONTENT_CATEGORIES["สารคดีและความรู้"]



def todays_content_plan(today=None) -> dict:
    """คืนเสาหลักและหมวดย่อยตามสัดส่วน 50/30/15/5 ในรอบ 20 วัน"""
    if today is None:
        today = datetime.datetime.now(datetime.timezone.utc).date()
    day = today.toordinal()
    cycle_index = day % len(CONTENT_PILLAR_CYCLE)
    cycle_number = day // len(CONTENT_PILLAR_CYCLE)
    pillar = CONTENT_PILLAR_CYCLE[cycle_index]
    categories = CONTENT_CATEGORIES[pillar]
    # หมวดย่อยหมุนตามลำดับครั้งที่เสาหลักนี้ปรากฏ ไม่ให้หลายวันติดกันวนหัวข้อย่อยเดียว
    occurrence = sum(1 for item in CONTENT_PILLAR_CYCLE[:cycle_index] if item == pillar)
    category = categories[(cycle_number + occurrence) % len(categories)]
    return {"pillar": pillar, "category": category}


PROMPT = """คุณเป็นนักเขียนบทและผู้กำกับภาพสำหรับคลิปสารคดีความรู้ภาษาไทย สร้างเรื่องที่แม่นยำ เข้าใจง่าย และชวนติดตามด้วยภาษาพูดเป็นธรรมชาติ

ประวัติหัวข้อ 60 เรื่องล่าสุด (เลือกเรื่องใหม่และมุมเล่าที่แตกต่าง):
{history}
เสาหลักเนื้อหาวันนี้: {content_pillar}
หมวดย่อยวันนี้: {category}

แนวทางเนื้อหา:
- ทำตามเสาหลักและหมวดย่อยที่กำหนด สัดส่วนระยะยาวคือ ความรู้ 50%, Mystery & Storytelling 30%, Viral Entertainment 15%, ความบันเทิง/อารมณ์ขัน 5%
- เลือกข้อเท็จจริงที่มีฐานรองรับ แยกฉันทามติ ผลเบื้องต้น สมมติฐาน และประเด็นถกเถียงให้ชัดเจน; ระบุขอบเขตหลักฐานใน narration เมื่อจำเป็น
- ใช้ตัวเลข วันที่ ชื่อบุคคล กลไก และแหล่งอ้างอิงเท่าที่มั่นใจ source_hint ใส่เฉพาะแหล่งที่ระบุได้อย่างมั่นใจ มิฉะนั้นใช้ []
- What If แยกสมมติฐานจากความรู้ที่ยืนยันแล้ว; Mystery สร้างจากหลักฐาน และอธิบายตรงไปตรงมาเมื่อยังไม่มีคำตอบ
- title ตั้งชื่อชัดและน่าสนใจ; description 1–2 ประโยค; hashtags 3–5 รายการขึ้นต้น # ไม่มีช่องว่าง

การเล่าเรื่อง:
- ฉาก 1 คือ HOOK: เปิดด้วยประเด็นที่น่าสนใจที่สุดทันที เลือกได้ทั้งคำถาม ข้อเท็จจริง ปริศนา ความขัดแย้ง หรือการค้นพบตามความเหมาะสม ไม่ทักทายและไม่ใช้รูปแบบซ้ำทุกคลิป
- HOOK จบใน 3–5 วินาที ไม่เกิน {hook_max} ตัวอักษร โดยตั้งเป้าหนึ่งประโยค ภาพฉากแรกต้องสื่อประเด็นนี้
- ฉาก 2 รับช่วงด้วยคำตอบ เบาะแส หรือบริบทใหม่ แล้วพาเรื่องเดินหน้าต่อ
- เลือกโครงเรื่องที่เหมาะกับหัวข้อ เช่น Mystery, Discovery, Cause & Effect, Contrast, Documentary หรือ Hidden Mechanism
- เชื่อมทุกฉากเป็นเรื่องเดียว แต่ละฉากมีประเด็นหลักหนึ่งอย่างและภาพที่อธิบายประเด็นนั้นได้
- อธิบาย What, Why, How และความสำคัญเท่าที่ข้อมูลรองรับ; ให้มีความคืบหน้าทุก 1–2 ฉาก และคลี่คลายประเด็นเปิดเรื่องในตอนจบ
- แบ่งฉากตามจังหวะการเล่าและการเปลี่ยนข้อมูล/ภาพ ไม่ใช่จำนวนประโยค; รวมส่วนที่ใช้ภาพเดียวกันได้ และแยกเมื่อมีประเด็น ภาพ การกระทำ หรือแนวคิดใหม่ที่ควรนำเสนอแยกกัน
- ตั้งเป้าความยาวเสียงบรรยายต่อฉากประมาณ 2–4 วินาที เพื่อให้ภาพเปลี่ยนตามเนื้อหาได้กระชับ; ฉาก 5 วินาทีขึ้นไปควรแยกเป็นฉากย่อยเมื่อมีจุดเปลี่ยนของข้อมูล การกระทำ หรือภาพ
- หนึ่งฉากควรมีประเด็นภาพหลักเพียงหนึ่งอย่าง และใช้บทพากย์สั้น กระชับ เป็นหน่วยความคิดที่จบได้ในตัวเอง โดยไม่ตัดประโยคจนฟังไม่เป็นธรรมชาติ
- เมื่อมีการเปลี่ยนวัตถุ มุมมอง ขั้นตอน หรือแนวคิด ให้สร้างฉากใหม่แทนการค้างภาพเดิมตลอดคำอธิบายยาว ๆ; หลีกเลี่ยงการใช้ภาพหรือมุมกล้องเดิมติดกัน เว้นแต่จำเป็นต่อความต่อเนื่อง
- วิเคราะห์และกำหนดจำนวนฉากจากเนื้อหาจริงโดยอิสระ ไม่มีจำนวนฉากขั้นต่ำหรือสูงสุดที่ต้องทำให้ครบ และห้ามเพิ่มฉากเพียงเพื่อให้ได้จำนวนหรือเวลาตามเป้า
- ให้ความสำคัญกับการเล่าเรื่องที่เป็นธรรมชาติ ความชัดเจน และภาพที่สื่อสารได้ตรงประเด็น โดยรักษาจังหวะภาพให้กระชับ
- ใช้ภาษาไทยพูดจริง ลื่นไหล มีจังหวะพัก ไม่อัดข้อมูลและไม่เร้าอารมณ์ทุกประโยค

บทพากย์:
- เขียนเป็นภาษาไทยธรรมชาติ เหมือนผู้บรรยายสารคดีเล่าให้คนฟังหนึ่งคน
- อธิบายศัพท์เฉพาะด้วยภาษาง่าย และใช้การเปรียบเทียบเมื่อมีฐานรองรับ
- เขียนตัวเลขทศนิยม หน่วย และตัวย่อวิทยาศาสตร์เป็นคำอ่านไทยใน narration เช่น 37.2 = “สามสิบเจ็ดจุดสอง”, CO₂ = “คาร์บอนไดออกไซด์”
{kw_rule}
การออกแบบภาพ:
- ทุกฉากต้องมี image_prompt ภาษาอังกฤษ แนวตั้ง 9:16 และมีจุดสนใจหลักชัดเจน
- main_subject, visual_action, must_show, color_mood, visual_continuity และ character_action ใช้ภาษาอังกฤษทั้งหมด
- เมื่อมีตัวละคร character_action ต้องระบุท่าทางที่อ่านออกทันที: ลำตัว/แขนขา + สีหน้า + ปฏิสัมพันธ์กับวัตถุหรือสภาพแวดล้อม; ถ้ามี ORBI ให้ระบุการเคลื่อนที่/เอียง/หมุน/ระดับการลอยและสีหน้าหน้าจอที่ต่างจาก OZONE
- ให้ตัวละครตอบสนองต่ออุณหภูมิและแรงแวดล้อมตามข้อมูลจริงของฉาก (หนาว/ร้อน/ลม/ฝน/แรงกระแทก/อันตราย/การค้นพบ) ห้ามแต่งสภาพอากาศหรืออุณหภูมิที่ narration ไม่รองรับ
- เปลี่ยน action และ silhouette ระหว่างฉากติดกัน; หลีกเลี่ยงการยืนเฉย ยิ้ม มอง หรือชี้ซ้ำๆ โดยไม่มีเหตุผล
- character_action ต้องเป็นคำอธิบายภาษาอังกฤษ 1–3 วลีที่เห็นได้ในภาพนิ่ง ไม่ใช่คำสั่งนามธรรม
- เมื่อมีตัวละคร character_action ต้องระบุท่าทางที่อ่านออกทันที: ลำตัว/แขนขา + สีหน้า + ปฏิสัมพันธ์กับวัตถุหรือสภาพแวดล้อม; ถ้ามี ORBI ให้ระบุการเคลื่อนที่/เอียง/หมุน/ระดับการลอยและสีหน้าหน้าจอที่ต่างจาก OZONE
- ให้ตัวละครตอบสนองต่ออุณหภูมิและแรงแวดล้อมตามข้อมูลจริงของฉาก (หนาว/ร้อน/ลม/ฝน/แรงกระแทก/อันตราย/การค้นพบ) ห้ามแต่งสภาพอากาศหรืออุณหภูมิที่ narration ไม่รองรับ
- เปลี่ยน action และ silhouette ระหว่างฉากติดกัน; หลีกเลี่ยงการยืนเฉย ยิ้ม มอง หรือชี้ซ้ำๆ โดยไม่มีเหตุผล
- character_action ต้องเป็นคำอธิบายภาษาอังกฤษ 1–3 วลีที่เห็นได้ในภาพนิ่ง ไม่ใช่คำสั่งนามธรรม
- visual_intent เลือก object_focus / scientific_illustration / cross_section / process_visualization / scale_comparison / environmental_context ให้ตรงกับหน้าที่ของภาพ
- main_subject ระบุวัตถุหรือแนวคิดหลักหนึ่งอย่าง; visual_action ระบุสิ่งที่มองเห็นว่ากำลังเกิดขึ้น; must_show ระบุรายละเอียดจำเป็น 1–4 ข้อ
- camera_angle เลือกจาก wide_establishing | medium | close_up | macro | top_down | low_angle | side_profile | over_shoulder | three_quarter ตามสิ่งที่ต้องการอธิบาย
- color_mood ใช้โทนสีที่กลมกลืนกันตลอดคลิป เปลี่ยนเมื่อสถานที่หรือเนื้อหาต้องการ
- visual_continuity อธิบายความสัมพันธ์กับฉากก่อน โดยรักษาสถานที่ เวลา ทิศทาง และตำแหน่งของวัตถุเมื่อเป็นเหตุการณ์ต่อเนื่อง
- has_living เป็น true เมื่อฉากมีคน สัตว์ หรือสิ่งมีชีวิต; กรณีอื่นเป็น false
- วัตถุและสิ่งมีชีวิตคงรูปร่าง สัดส่วน วัสดุ และโครงสร้างตามจริง; OZONE/ORBI ใช้ดีไซน์ตามภาพอ้างอิง
{char_rule}{image_rules}

ส่งออก JSON ที่สมบูรณ์ตามโครงสร้างนี้เท่านั้น:
{{"topic":"หัวข้อสั้นๆ", "title":"ชื่อคลิป", "description":"คำอธิบายใต้คลิป", "hashtags":["#แฮชแท็ก"], "source_hint":[],
  "scenes":[{{"id":1, "narration":"ข้อความพากย์",{kw_field} "has_living":true,{char_field} "visual_intent":"object_focus", "main_subject":"the single main object or concept, in English", "visual_action":"the visible action, in English", "must_show":["essential visual detail, in English"], "camera_angle":"wide_establishing", "color_mood":"warm cream and mint", "visual_continuity":"Opening establishing view", "character_action":"OZONE reaches toward the main subject while ORBI hovers nearby", "image_prompt":"..."}}]}}
"""


class NonRetryable(Exception):
    """ข้อผิดพลาดถาวรที่ลองซ้ำกับโมเดลเดิมไม่ช่วย (400, 401, 403, 404)"""


class RateLimited(Exception):
    """HTTP 429: รอเวลาที่ผู้ให้บริการแจ้งก่อนลองโมเดลเดิมอีกครั้ง"""

    def __init__(self, message: str, wait_seconds: float = 15.0):
        super().__init__(message)
        self.wait_seconds = max(1.0, wait_seconds)


def rate_limit_wait(r: requests.Response) -> float:
    """อ่านเวลารอจาก Retry-After หรือข้อความ error ของผู้ให้บริการ"""
    retry_after = r.headers.get("Retry-After", "")
    try:
        if retry_after:
            return max(1.0, float(retry_after))
    except (TypeError, ValueError):
        pass

    # Groq มักแจ้งรูปแบบ 'Please try again in 15.1875s'
    try:
        payload = r.json()
        message = str(payload.get("error", {}).get("message", ""))
    except (ValueError, AttributeError):
        message = ""

    match = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)\s*s", message, re.I)
    if match:
        return max(1.0, float(match.group(1)))

    # รองรับข้อความจากผู้ให้บริการที่ใช้คำว่า retry/reset
    match = re.search(r"(?:retry|reset).*?([0-9]+(?:\.[0-9]+)?)\s*s", message, re.I)
    if match:
        return max(1.0, float(match.group(1)))
    return 15.0


def check_status(tag: str, r: requests.Response):
    print(f"[{tag}] HTTP {r.status_code}")
    if r.status_code == 429:
        raise RateLimited(f"HTTP 429: {r.text[:300]}", rate_limit_wait(r))
    if r.status_code in (400, 401, 403, 404):
        raise NonRetryable(f"HTTP {r.status_code}: {r.text[:300]}")
    r.raise_for_status()


def call_gemini(prompt: str, model: str) -> str:
    key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = requests.post(
        url,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        timeout=120,
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": float(os.getenv("SCRIPT_TEMPERATURE", "0.65")),
                "maxOutputTokens": GEMINI_MAX_OUTPUT_TOKENS,
            },
        },
    )
    check_status(f"gemini:{model}", r)
    cand = r.json()["candidates"][0]
    if cand.get("finishReason") == "MAX_TOKENS":
        print(f"WARNING: [gemini:{model}] คำตอบถูกตัดที่เพดานโทเคน ({GEMINI_MAX_OUTPUT_TOKENS}) JSON อาจไม่สมบูรณ์")
    return cand["content"]["parts"][0]["text"]


def call_groq(prompt: str, model: str) -> str:
    key = os.environ["GROQ_API_KEY"]
    body = {
        "model": model,
        "temperature": float(os.getenv("SCRIPT_TEMPERATURE", "0.65")),
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}],
        # โควตาฟรีของ Groq จำกัดโทเคน/นาทีต่ำ (~8K) จึงจำกัดการ "คิด" และความยาวคำตอบ
        "max_completion_tokens": GROQ_MAX_TOKENS,
    }
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        timeout=120,
        json=body,
    )
    check_status(f"groq:{model}", r)
    return r.json()["choices"][0]["message"]["content"]


def parse(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(cleaned)


def normalize_topic(topic: str) -> str:
    """Normalize topic text for duplicate comparison (case/space/punctuation-insensitive).

    v6.6.1: เก็บอักขระกลุ่ม Mark (สระบน/ล่าง วรรณยุกต์ ไม้ไต่คู้ ฯลฯ) ไว้ด้วย
    เดิมใช้ [^\\w] ซึ่งตัดอักขระเหล่านี้ทิ้ง ทำให้คำภาษาไทยที่ต่างกันที่สระ/วรรณยุกต์ถูกมองว่าเหมือนกัน
    """
    text = unicodedata.normalize("NFC", str(topic or "")).casefold()
    return "".join(ch for ch in text if unicodedata.category(ch)[0] in "LNM")


SIMILAR_TOPIC_RATIO = float(os.getenv("SIMILAR_TOPIC_RATIO", "0.75"))
SUBSTRING_MIN_CHARS = 12  # v6.6.1: กฎ "เป็นข้อความย่อยของกัน" ใช้เมื่อสั้นสุดยาว >= 12 ตัว (เดิม 8) กันจับผิดหัวข้อเก่าที่สั้นมาก
MAX_DUPLICATE_TOPIC_RETRIES = 2  # ลองเปลี่ยนหัวข้อเพิ่มได้สูงสุด 2 ครั้งต่อ Workflow


def similar_topic(topic: str, used_topics: list[str]) -> str | None:
    """Return the matching recent topic for exact/near-duplicate titles, else None.

    Semantic similarity is also instructed in the prompt; this lightweight guard
    catches exact, contained, and high-text-overlap duplicates without validating
    any other part of the script.
    """
    candidate = normalize_topic(topic)
    if not candidate:
        return None
    for old in used_topics[-60:]:
        previous = normalize_topic(old)
        if not previous:
            continue
        if candidate == previous:
            return str(old)
        if min(len(candidate), len(previous)) >= SUBSTRING_MIN_CHARS and (candidate in previous or previous in candidate):
            return str(old)
        if min(len(candidate), len(previous)) >= 8:
            if difflib.SequenceMatcher(None, candidate, previous).ratio() >= SIMILAR_TOPIC_RATIO:
                return str(old)
    return None


class DuplicateTopicError(ValueError):
    """Only duplicate topics trigger a focused regeneration; other quality checks do not."""
    def __init__(self, candidate: str, previous: str):
        self.candidate = candidate
        self.previous = previous
        super().__init__(f"หัวข้อ '{candidate}' ซ้ำหรือใกล้เคียงกับ 60 เรื่องล่าสุด: '{previous}'")


def topic_retry_prompt(prompt: str, candidate: str, previous: str) -> str:
    """Ask for a new topic only; avoid revalidating or rewriting for other quality rules."""
    return (
        prompt
        + "\n\nหัวข้อที่เสนอซ้ำ/ใกล้เคียงกับประวัติ: " + repr(candidate)
        + " (ใกล้เคียงกับ: " + repr(previous) + ")."
        + " กรุณาเลือกหัวข้อใหม่ที่แตกต่างจากแก่นเรื่องเดิมอย่างชัดเจนภายในหมวดย่อยที่กำหนด "
        + "แล้วสร้าง Script JSON ฉบับสมบูรณ์ใหม่ โดยคงข้อกำหนดเดิมทั้งหมด ห้ามเพียงเปลี่ยนชื่อหรือเปลี่ยนมุมเล่า"
    )




def prepare_script(d: dict) -> dict:
    """v6.4: ไม่มีการตรวจคุณภาพบท/ไม่ปฏิเสธบท (ยกเว้นหัวข้อซ้ำ; ผู้ใช้ตรวจคลิปเองก่อนโพสต์)
    ทำเพียงปรับข้อมูลให้ขั้นถัดไปใช้งานได้: เติมค่าสำรอง, จัดรหัสตัวละคร/placement, ตัด keywords ที่ไม่อยู่ใน narration
    ข้อผิดพลาดเดียวที่ยังโยนคือบทไม่มีฉากที่พากย์ได้เลย (ไม่มีอะไรให้ผลิตต่อ)"""
    if not isinstance(d, dict):
        raise ValueError("ผลลัพธ์ไม่ใช่ JSON object")
    scenes = []
    for s in d.get("scenes") or []:
        if isinstance(s, dict) and str(s.get("narration", "")).strip():
            scenes.append(s)
        else:
            print("WARNING: ข้ามฉากที่ไม่มี narration")
    if not scenes:
        raise ValueError("ไม่มีฉากที่มี narration ในคำตอบ")
    d["scenes"] = scenes
    d["topic"] = str(d.get("topic") or d.get("title") or "ไม่ระบุหัวข้อ").strip()
    d["title"] = str(d.get("title") or d["topic"]).strip()
    for i, s in enumerate(scenes, 1):
        s["id"] = i
        if str(s.get("camera_angle", "")).strip().lower() not in VALID_ANGLES:
            s["camera_angle"] = "medium"
        else:
            s["camera_angle"] = str(s["camera_angle"]).strip().lower()
        for field, fallback in (("color_mood", "warm cream and mint pastel"), ("visual_continuity", "Maintain continuity with the established subject and setting"), ("character_action", "")):
            if not isinstance(s.get(field), str):
                s[field] = fallback
        s["image_prompt"] = str(s.get("image_prompt", "")).strip()
        s.pop("must_show_text", None)  # v6.8.1: ไม่มีขั้นเรนเดอร์ข้อความ จึงไม่เก็บฟิลด์นี้
        s["characters"] = normalize_characters(s.get("characters")) if CHARACTERS_ENABLED else []
        # ฉาก 1 = hero_center เสมอ, ฉากอื่น = bottom_left (ปรับให้เองแทนการปฏิเสธบท)
        s["placement"] = ("hero_center" if i == 1 else normalize_placement(s.get("placement"), i)) if s["characters"] else ""
        has_living = coerce_bool(s.get("has_living"))
        if has_living is None:
            has_living = bool(extract_identities(s["image_prompt"]))
        s["has_living"] = True if s["characters"] else has_living
        if KEYWORDS_ENABLED:
            narr = str(s["narration"])
            raw_kws = s.get("keywords") or []
            if isinstance(raw_kws, str):
                raw_kws = [raw_kws]
            clean = []
            for k in raw_kws if isinstance(raw_kws, list) else []:
                k = str(k).strip()
                if 2 <= len(k) <= KEYWORD_MAX_CHARS and k in narr and k not in KEYWORD_STOPWORDS and k not in clean:
                    clean.append(k)
            s["keywords"] = clean[:2]
    return d


def clean_post_info(d: dict) -> None:
    """(v4.9) description + hashtags สำหรับโพสต์ ไม่ถูกต้อง/ขาด = WARNING และใช้ค่าสำรอง ไม่ปฏิเสธทั้งบท"""
    desc = re.sub(r"\s+", " ", str(d.get("description") or "")).strip()
    if not desc:
        print("WARNING: ไม่มี description จาก AI -> ใช้ชื่อคลิปแทน")
        desc = str(d.get("title", "")).strip()
    raw = d.get("hashtags") or []
    if isinstance(raw, str):
        raw = re.split(r"[\s,]+", raw)
    tags: list[str] = []
    for t in raw if isinstance(raw, list) else []:
        t = "#" + re.sub(r"[\s#]+", "", str(t))
        if len(t) > 1 and t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    if not tags:
        print("WARNING: ไม่มี hashtags จาก AI -> ไม่ใส่แฮชแท็ก")
    d["description"], d["hashtags"] = desc, tags[:5]


def write_post_info(d: dict) -> None:
    """(v4.9) output/post_info.txt: ชื่อคลิป + คำอธิบาย + แฮชแท็ก สำหรับคัดลอกไปโพสต์"""
    text = f"{d['title']}\n\n{d['description']}\n\n{' '.join(d['hashtags'])}\n"
    (OUT / "post_info.txt").write_text(text, encoding="utf-8")



def resume_existing_script() -> bool:
    """v6.3.2: ทำต่อจากรอบที่ล้ม — ถ้าระบบ resume เปิดอยู่ (RESUME_FROM_WIP=1) และมี script.json ที่ใช้ได้ ใช้บทเดิม ไม่เรียก AI ซ้ำ"""
    if os.getenv("RESUME_FROM_WIP") != "1":
        return False
    try:
        d = json.loads((OUT / "script.json").read_text(encoding="utf-8"))
        ok = bool(str(d.get("topic", "")).strip()) and isinstance(d.get("scenes"), list) and len(d["scenes"]) > 0
    except Exception:
        return False
    if not ok:
        return False
    if not (OUT / "post_info.txt").exists():
        try:
            write_post_info(d)
        except Exception as e:
            print(f"WARNING: สร้าง post_info.txt ใหม่ไม่ได้ ({e})")
    print(f"[resume] ใช้บทเดิมจากรอบก่อน ข้ามขั้นเขียนบท | หัวข้อ: {d.get('topic')} | {len(d['scenes'])} ฉาก")
    return True


def main():
    if resume_existing_script():
        return
    all_history = HISTORY.read_text(encoding="utf-8").strip().splitlines() if HISTORY.exists() else []
    history = all_history[-60:]
    plan = todays_content_plan()
    prompt = PROMPT.format(
        history="\n".join(f"- {h}" for h in history) or "(ยังไม่มี)",
        hook_max=HOOK_MAX_CHARS,
        category=plan["category"],
        content_pillar=plan["pillar"],
        image_rules=image_rules(),
        kw_rule=keyword_prompt_parts()[0],
        kw_field=keyword_prompt_parts()[1],
        char_rule=character_prompt_parts()[0],
        char_field=character_prompt_parts()[1],
    )
    print(f"แผนเนื้อหา: {plan['pillar']} | หมวดย่อย: {plan['category']} | ระดับรายละเอียดภาพ: {IMAGE_DETAIL_LEVEL}")

    # (ชื่อผู้ให้บริการ, โมเดล, ฟังก์ชัน)
    providers = []
    if os.getenv("GEMINI_API_KEY"):
        for m in [GEMINI_MODEL] + [x for x in GEMINI_FALLBACKS if x != GEMINI_MODEL]:
            providers.append(("gemini", m, call_gemini))
    if os.getenv("GROQ_API_KEY"):
        providers.append(("groq", GROQ_MODEL, call_groq))
    if not providers:
        sys.exit("ไม่พบ GEMINI_API_KEY หรือ GROQ_API_KEY ใน Secrets")

    duplicate_retries = 0
    for name, model, fn in providers:
        active_prompt = prompt
        for attempt in range(1, 4):
            try:
                raw = fn(active_prompt, model)
                parsed = parse(raw)
                proposed_topic = str(parsed.get("topic") or parsed.get("title") or "").strip()
                matched_topic = similar_topic(proposed_topic, history)
                if matched_topic:
                    raise DuplicateTopicError(proposed_topic, matched_topic)
                data = prepare_script(parsed)
                clean_post_info(data)
                write_post_info(data)
                data["provider"] = name
                data["model"] = model
                (OUT / "script.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                total = sum(len(s["narration"].strip()) for s in data["scenes"])
                print(f"OK ({name}:{model}) หัวข้อ: {data['topic']} | {len(data['scenes'])} ฉาก | {total} ตัวอักษร (ตรวจหัวข้อซ้ำ 60 เรื่องล่าสุดเท่านั้น; คุณภาพด้านอื่นคุมด้วย Prompt)")
                return
            except DuplicateTopicError as e:
                if duplicate_retries < MAX_DUPLICATE_TOPIC_RETRIES:
                    duplicate_retries += 1
                    print(f"[{name}:{model}] {e} -> ขอหัวข้อใหม่ ({duplicate_retries}/{MAX_DUPLICATE_TOPIC_RETRIES})")
                    # Regenerate only for duplicate-topic protection; no other validator/retry is used.
                    active_prompt = topic_retry_prompt(prompt, e.candidate, e.previous)
                    continue
                # Never stop production solely because the model keeps proposing a duplicate.
                print(f"WARNING: AI ยังเสนอหัวข้อซ้ำหลังลองเปลี่ยน {MAX_DUPLICATE_TOPIC_RETRIES} ครั้ง -> ใช้คำตอบล่าสุดและผลิตต่อ; ผู้ใช้ตรวจเองก่อนโพสต์")
                data = prepare_script(parsed)
                clean_post_info(data)
                write_post_info(data)
                data["provider"] = name
                data["model"] = model
                (OUT / "script.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                total = sum(len(s["narration"].strip()) for s in data["scenes"])
                print(f"OK ({name}:{model}) หัวข้อ: {data['topic']} | {len(data['scenes'])} ฉาก | {total} ตัวอักษร (ผลิตต่อแม้หัวข้อซ้ำ)")
                return
            except RateLimited as e:
                if attempt < 3:
                    print(f"[{name}:{model}] ติด Rate Limit -> รอ {e.wait_seconds:.1f} วินาทีแล้วลองใหม่")
                    time.sleep(e.wait_seconds)
                    continue
                print(f"[{name}:{model}] ติด Rate Limit ครบจำนวนครั้ง -> ลองตัวถัดไป")
                break
            except NonRetryable as e:
                print(f"[{name}:{model}] ใช้ไม่ได้ ข้ามไปตัวถัดไป -> {e}")
                break
            except Exception as e:
                print(f"[{name}:{model}] รอบ {attempt}: {type(e).__name__}: {e}")
            time.sleep(5)
        print(f"[{name}:{model}] ล้มเหลว -> ลองตัวถัดไป")

    sys.exit("ล้มเหลวทุกผู้ให้บริการ ดู log ด้านบน")


if __name__ == "__main__":
    main()
