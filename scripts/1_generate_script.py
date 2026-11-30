"""ขั้น 1: สร้างบทความรู้แปลกๆ + แบ่งฉาก -> output/script.json

ผู้ให้บริการ: Gemini (หลัก, ลองหลายรุ่นตามลำดับ) -> Groq (สำรอง) ทั้งคู่มี free tier
Secrets: GEMINI_API_KEY (จำเป็น), GROQ_API_KEY (แนะนำเป็นตัวสำรอง)
ตัวแปร env ที่ปรับได้:
  - GEMINI_MODEL            (ค่าเริ่มต้น: gemini-3.8-flash)
  - GEMINI_FALLBACK_MODELS  (ค่าเริ่มต้น: gemini-3.6-flash,gemini-3.5-flash-lite  คั่นด้วยจุลภาค)
  - GROQ_MODEL              (ค่าเริ่มต้น: openai/gpt-oss-120b)
  - CHARACTERS_ENABLED      (ค่าเริ่มต้น: 1; v4.7) เปิด/ปิดตัวละครประจำคลิป OZONE + ORBI (ปิด = ไม่ขอฟิลด์ characters และไม่ส่งภาพอ้างอิง)
  - จำนวนฉาก: 8–12 ฉากเป็นแนวทางทั่วไป ไม่ใช่โควตา; ปรับตามเนื้อหาและเวลาพากย์จริง รวมฉากเมื่อภาพเดียวสื่อได้ครบ และแยกเมื่อมีประเด็น/ภาพใหม่ที่จำเป็น
  - SIMILAR_TOPIC_RATIO   (ค่าเริ่มต้น: 0.75; v6.1) ความคล้ายหัวข้อ (0-1) ที่ถือว่าซ้ำกับหัวข้อเก่า
  - HOOK_MAX_CHARS        (ค่าเริ่มต้น: 80; v6.0) ความยาวสูงสุดของ HOOK ทั้งหมด ไม่ว่าจะใช้วลีขึ้นต้นหรือไม่
  - IMAGE_DETAIL_LEVEL      (ค่าเริ่มต้น: standard; ใช้ rich ถ้าต้องการรายละเอียดมากขึ้น) กำหนดความละเอียดของ image_prompt และสไตล์ภาพ
  - SUBTITLES_ENABLED / SUBTITLE_KEYWORDS_ENABLED  (ค่าเริ่มต้น 1/1; ปิดอย่างใดอย่างหนึ่ง = ไม่ขอ keywords สำหรับซับสีเหลืองจาก AI)
  - GEMINI_MAX_OUTPUT_TOKENS / GROQ_MAX_TOKENS  (ค่าเริ่มต้น: 16384 / 6000) เพดานโทเคนคำตอบ กัน JSON ถูกตัด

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
import requests

from style import (
    CHARACTERS, CHARACTERS_ENABLED, PLACEMENTS, BOTTOM_RIGHT_RE, normalize_placement, IMAGE_DETAIL_LEVEL, coerce_bool, extract_identities, has_face_words,
    normalize_characters, raw_character_items, strip_identity,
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
HOOK_MAX_CHARS = int(os.getenv("HOOK_MAX_CHARS", "80"))  # v6.0: ความยาวสูงสุดของ HOOK ทั้งหมด
# เพดานโทเคนคำตอบ (v3.8: image_prompt ยาวขึ้น) Gemini นับโทเคนที่ "คิด" รวมด้วย จึงตั้งสูงไว้ก่อน
GEMINI_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "16384"))
# Groq ฟรีจำกัดโทเคน/นาทีต่ำ (~8K รวม prompt) จึงไม่ยกเพดานเกิน 6000 โดยอัตโนมัติ
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "6000"))
# v5.9: จำนวนฉากเป็นแนวทาง ไม่ใช่เงื่อนไขตัดสินบท; คง env เดิมไว้เพื่อความเข้ากันได้

# รายการ camera_angle ที่อนุญาต ใช้ร่วมกันทั้ง Prompt/Validator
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
    """คืนกฎตัวละครและฟิลด์ JSON; ปิด CHARACTERS_ENABLED แล้วไม่ส่งทั้งคู่"""
    if not CHARACTERS_ENABLED:
        return "", ""
    o, r = CHARACTERS["ozone"]["name"], CHARACTERS["robot"]["name"]
    rule = (
        f"- ตัวละคร: {o} (เด็กชายนักสำรวจชุดอวกาศ) และ {r} (หุ่นยนต์ลอยตัวกลม) ระบบแนบภาพอ้างอิงและกำหนดรูปลักษณ์เอง "
        "ไม่ต้องบรรยายหน้าตา/ชุด และไม่ต้องใส่ IDENTITY LOCK ให้สองตัวนี้\n"
        "- ทุกฉากมี characters เป็นลิสต์ของ ozone/robot หรือ [] ใช้เมื่อช่วยอธิบายหรือเพิ่มความเป็นมิตร ไม่ต้องมีทุกคลิป "
        "ฉากเน้นข้อเท็จจริง (ภาพตัดขวาง ภาพขยาย จำนวน ขนาด สัดส่วน) ใช้ [] ได้\n"
        f"- เมื่อใช้ ให้เรียก {o}/{r} ด้วยชื่อตรงตัวใน image_prompt (ห้ามใช้คำว่า robot) ระบุท่าทาง การกระทำ ตำแหน่งตาม narration; "
        "ห้ามเพิ่มข้อเท็จจริง วัตถุ หรือเหตุการณ์ที่บทไม่พูดถึง และห้ามถือสิ่งของที่บทไม่กล่าวถึง (ท่า: ชี้ ดู ประหลาดใจ ยืนมอง)\n"
        f"- {r} มีได้ตัวเดียว ลอยกลางอากาศ สีหน้าเขียนเป็น \"{r}'s screen shows ...\" เน้นสงสัยแบบนักสำรวจ "
        "(curious wide round eyes, head tilted) เปลี่ยนเมื่อบทต้องการชัดเจน; narration เป็นเสียงผู้บรรยายคนเดียว ตัวละครไม่มีบทพูด\n"
        "- ทุกฉากที่มีตัวละครเลือก placement: ฉาก 1 = hero_center (ตัวใหญ่กลางภาพ); ฉากอื่น = bottom_left "
        f"({o} ยืนบนพื้นเดียวกับวัตถุหลักทางซ้าย ขนาดกลางเห็นเต็มตัว; {r} ลอยใกล้ระดับไหล่ มองจุดโฟกัส) "
        "ห้ามบังจุดโฟกัส เว้นมุมขวาล่างไว้ (ห้ามเอ่ยมุมขวาล่างใน image_prompt)\n"
        "- ฉากหลังต้องเป็นฉากของหัวข้อจริง ห้ามหาฉากทั่วไป (สวนสาธารณะ ทุ่งหญ้า) มาให้ตัวละครยืน"
    )
    return rule + "\n", ' "characters": ["ozone", "robot"], "placement": "hero_center",'


def image_rules() -> str:
    """กฎ image_prompt ตาม IMAGE_DETAIL_LEVEL"""
    common = (
        "- image_prompt 1–2 ประโยค ราว 250–450 ตัวอักษร (ภาพตัดขวาง/กลไกขยายได้) ใช้คำบรรยายเชิงบวกเท่านั้น (โมเดลภาพไม่มี negative prompt) "
        "เริ่มด้วย subject + action + setting แล้วเรียงรายละเอียดจากสำคัญไปรอง; ห้ามละรายละเอียดที่ทำให้ข้อเท็จจริงเปลี่ยน\n"
        "- เรียบง่าย: จุดโฟกัสหลักเดียว ฉากหลังเดียว โทนสีหลักเดียว องค์ประกอบสำคัญไม่เกิน 3 (ยกเว้นภาพตัดขวาง/กลไกที่ต้องใช้หลายส่วนเพื่อความถูกต้อง) "
        "ห้ามเส้นกริด ลวดลายนามธรรม หรือของหลายสิบชิ้นกระจายทั่วภาพ\n"
        "- วาดตามที่ narration พูดให้ตรงทั้งการกระทำ จำนวน ขนาด สัดส่วน สี ตำแหน่ง; สื่อจำนวน/สัดส่วนด้วยองค์ประกอบภาพ ไม่เขียนตัวเลขบนภาพ; "
        "ถ้าพูดถึงสิ่งที่เชื่อมโยงกันหลายจุด ต้องเห็นอย่างน้อยสองจุดและเห็นการเชื่อมโยงจริง\n"
        "- แนวคิดนามธรรม (เวลา ความเร็ว พลังงาน แรงโน้มถ่วง) แปลงเป็นภาพรูปธรรมชิ้นเดียวที่เข้าใจทันที (เช่น นาฬิกาเรือนเดียวขนาดใหญ่เหนือวัตถุหลัก) "
        "ห้ามใช้ภาพวงวน/เปลวไฟ/ลายหมุนแทนสิ่งที่เป็นรูปธรรม\n"
        "- ความถูกต้องก่อนความสวย: รักษารูปทรง สัดส่วน จำนวน ชั้น วัสดุ และสถานะของสสารตามจริง ไม่แน่ใจให้เลือกภาพเรียบง่ายที่ถูกต้อง; "
        "ภาพตัดขวางเรียงชั้นจากนอกเข้าในถูกต้อง ความหนาสมเหตุผล ขอบแต่ละชั้นชัด\n"
        "- ภาพ 9:16; เว้นช่วงล่าง ~18% สำหรับซับ ห้ามบังส่วนสำคัญ/ใบหน้า\n"
        "- เลือกมุมตามสาระ ไม่วนตามเลขฉาก: wide=บริบท, close_up/macro=รายละเอียด, top_down=ตำแหน่ง, side_profile=รูปทรง, low_angle=ความสูง, three_quarter=มิติ; ห้ามบิดสัดส่วน\n"
        "- ใช้แสง เงา และระยะเพิ่มมิติ; ไม่เติมของตกแต่งไร้เหตุผล\n"
        "- จุดสนใจเดียว ลดสิ่งรบกวน; ไม่มีข้อความ ตัวเลข โลโก้ ลายน้ำ หรือกรอบ\n"
        "- สิ่งที่มองไม่เห็นจากภายนอก (ใต้ดิน ในร่างกาย จุลชีพ ใต้ทะเลลึก อะตอม) เริ่มด้วย cross-section cutaway view หรือ close-up macro view "
        "ภาพต่อเนื่องเต็มผืนชนทุกขอบ\n"
        "- ฉาก has_living=false ห้ามคำเกี่ยวกับหน้าตา/แขนขา/ความน่ารัก (eyes, face, mouth, cheeks, smile, arms, legs, cute ฯลฯ); "
        "ฉาก has_living=true ให้เฉพาะสิ่งมีชีวิตมีหน้าตา ห้ามผูกหน้าตาเข้ากับวัตถุ\n"
    )
    if IMAGE_DETAIL_LEVEL == "rich":
        detail = (
            "- เพิ่มมิติ (foreground/middle ground/background แสง องค์ประกอบแวดล้อม) เท่าที่ช่วยเล่าเรื่อง ไม่ต้องครบทุกชั้น; "
            "ตัดรายละเอียดตกแต่งที่ทำให้ภาพคลาดเคลื่อนจากข้อเท็จจริง และแบ่งองค์ประกอบสำคัญหลายอย่างตามจังหวะการเล่า ไม่ยัดไว้ฉากเดียว\n"
        )
    else:
        detail = "- ใช้องค์ประกอบเท่าที่จำเป็น เพิ่มฉากหลัง/รายละเอียดประกอบเมื่อช่วยให้เข้าใจเรื่อง\n"
    tail = (
        "- สิ่งเดิมที่ปรากฏหลายฉากให้ใส่บรรทัดแยกท้าย image_prompt: `IDENTITY LOCK: [คำอธิบายภาษาอังกฤษ]` ขึ้นต้นด้วยชนิด/ชื่อเฉพาะที่ชัด "
        "(ไม่ใช่คำกว้างอย่าง bird) ยาวอย่างน้อย 25 ตัวอักษร ตามด้วยสี ลวดลาย สัดส่วน จุดเด่น แล้วคัดลอกคำต่อคำทุกฉาก "
        "เปลี่ยนได้เฉพาะท่าทาง กิจกรรม มุมกล้อง สภาพแวดล้อม; สิ่งใหม่ใช้ lock ใหม่; ใช้กับกลุ่มคน/สัตว์ได้; "
        "ของไม่มีชีวิตบรรยายเฉพาะรูปทรง สี วัสดุ ลวดลาย; แต่ละฉากบรรยายครบในตัว ห้ามใช้ \"same as previous image\"\n"
        "- ห้ามมีตัวหนังสือ ตัวเลข เครื่องหมายคำพูด หรือบอลลูนคำพูดในภาพ; ป้าย ใบเรือ โล่ และผนังเป็นพื้นผิวเปล่า"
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


def todays_category() -> str:
    """คงชื่อฟังก์ชันเดิมเพื่อความเข้ากันได้; คืนเสาหลักพร้อมหมวดย่อย"""
    plan = todays_content_plan()
    return f"{plan['pillar']} — {plan['category']}"


PROMPT = """คุณเป็นนักเขียนบทคลิปสั้นภาษาไทยแนว "ความรู้แปลกๆ ที่คนส่วนใหญ่ไม่รู้" เล่าแบบนักสำรวจที่พาคนดูค้นพบความลับทีละขั้น เข้าใจง่าย น่าเชื่อถือ

หัวข้อที่ใช้แล้ว (ห้ามซ้ำหรือใกล้เคียง):
{history}
แผนเนื้อหาประจำรอบ:
{content_pillar}
หมวดย่อยวันนี้ (เลือกหัวข้อใหม่ในหมวดนี้): {category}

สัดส่วนบรรณาธิการเป้าหมายในรอบ 20 คลิป:
- 50% สารคดีและความรู้: วิทยาศาสตร์ ธรรมชาติ ประวัติศาสตร์ อวกาศ ร่างกาย สัตว์ และข้อเท็จจริงอธิบายโลก
- 30% Mystery & Storytelling: ปริศนาจากเหตุการณ์จริง การค้นพบ กลไกที่ซ่อนอยู่ และเรื่องที่ค่อยๆ คลี่คลายด้วยหลักฐาน
- 15% Viral Entertainment: What If, ความเข้าใจผิด, การเปรียบเทียบสุดขั้ว และปรากฏการณ์ชวนทึ่ง โดยแยกสมมติฐานออกจากข้อเท็จจริง
- 5% ความบันเทิงและอารมณ์ขัน: เรื่องจริงแปลกหรือพฤติกรรมที่ชวนอมยิ้ม แต่ยังมีสาระและไม่แต่งเรื่อง
สัดส่วนนี้เป็นการกระจายประเภทหัวข้อในระยะยาว ไม่ใช่ระดับความสนุกของคลิป: ทุกคลิปต้องน่าติดตาม และคลิปสารคดีก็เล่าให้สนุกได้
ในแต่ละวันให้ทำตามเสาหลักและหมวดย่อยที่กำหนด ห้ามเปลี่ยนไปเสาหลักอื่นเพียงเพื่อให้เรื่องดูไวรัล

ความถูกต้อง:
- เลือกเฉพาะข้อเท็จจริงที่ตรวจสอบได้ ไม่มั่นใจให้เปลี่ยนเรื่อง ห้ามแต่งตัวเลข สถิติ วันที่ ชื่อบุคคล กลไก หรือคำพูดอ้างอิง
- แยกสถานะความรู้: ฉันทามติ / ผลเบื้องต้น / สมมติฐาน / ยังถกเถียง ถ้าไม่ใช่ฉันทามติ ให้บอกขอบเขตหลักฐานใน narration (เช่น "ในการทดลอง", "งานวิจัยบางชิ้นพบว่า") ห้ามสรุปเกินหลักฐานทั้งใน narration, title และ description; คำเด็ดขาด (ทุก/เสมอ/ทันที/แน่นอน/พิสูจน์แล้ว) ใช้เมื่อไม่มีข้อยกเว้นเท่านั้น
- source_hint คือแนวทางให้ผู้ใช้ตรวจเอง เฉพาะงานวิจัย/ผู้เขียน/ปี/หน่วยงานที่เกี่ยวข้องโดยตรงและจำได้มั่นใจ ห้ามแต่งชื่อรายงาน ผู้เขียน ปี DOI หรือ URL ไม่แน่ใจใช้ [] และห้ามสื่อว่าตรวจต้นฉบับแล้ว
- ความถูกต้องมาก่อนความไวรัล: ใช้แหล่งปฐมภูมิ/ผู้เชี่ยวชาญเมื่อมั่นใจ ไม่อ้างชื่อเพื่อประดับบท และไม่ขยายผลทดลองในสัตว์/แล็บ/กลุ่มตัวอย่างเฉพาะเป็นข้อสรุปทั่วไป
- What If ต้องแยกสมมติฐานจากหลักวิทยาศาสตร์ที่ทราบแล้ว; Mystery ต้องมีฐานหลักฐาน หากยังไม่มีคำตอบให้บอกว่ายังไม่ทราบ ห้ามแต่งเฉลย

ข้อมูลโพสต์: title = ชื่อคลิป; description = 1-2 ประโยคชวนติดตามโดยไม่เฉลยทั้งหมด; hashtags = 3-5 รายการ ขึ้นต้น # ไม่มีช่องว่าง

โครงเรื่อง:
- ฉาก 1 = HOOK: เปิดด้วยประเด็นที่ดึงดูดที่สุดทันที ไม่ทักทาย เลือกรูปแบบให้เหมาะกับหัวข้อได้อิสระ (ประโยคบอกเล่า คำถาม ปริศนา ข้อเท็จจริงที่คาดไม่ถึง ความขัดแย้ง การค้นพบ) ไม่บังคับให้ HOOK เป็นคำถามหรือใช้คำขึ้นต้นแบบใดแบบหนึ่ง และไม่ใช้แม่พิมพ์เดิมซ้ำทุกคลิป
- HOOK สั้น เข้าใจทันที 1–2 ประโยค (~5–10 วินาที) รวมไม่เกิน {hook_max} ตัวอักษร สร้างความสงสัยแต่เก็บกลไก/คำตอบไว้เปิดทีหลัง ต้องอิงข้อเท็จจริงและมีคำตอบในคลิป ห้ามเกินจริง ขู่ หรือถามสิ่งที่หลักฐานตอบไม่ได้
- ฉาก 2 รับช่วง HOOK ทันทีด้วยคำตอบ เบาะแส หรือบริบท ไม่เกริ่นซ้ำ
- เลือกโครงเรื่องตามหัวข้อ: Mystery, Discovery, Cause & Effect, Contrast, Documentary หรือ Hidden Mechanism; ไม่ใช้แม่แบบเดียวทุกคลิป
- ลำดับเรื่องยืดหยุ่น: เบาะแส → คำอธิบาย/หลักฐาน → มุมมองใหม่ → จุดสำคัญ → Payoff; ไม่บังคับ Big Reveal/หักมุม หากไม่มีให้จบด้วย insight ที่มีคุณค่า
- ฉาก 2 รับช่วง HOOK ทันที; ฉากกลางต้องต่อยอดกันเป็นเรื่องเดียว ไม่ใช่รายการข้อเท็จจริงแยกส่วน
- อธิบาย What (เกิดอะไร), Why/How (ทำไม/อย่างไร), So what (สำคัญอย่างไร) เท่าที่หลักฐานตอบได้; ศัพท์ยากแปลเป็นไทยง่ายๆ และเปรียบเทียบได้เมื่อมีฐานรองรับ
- หนึ่งฉาก = หนึ่งประเด็น/ภาพจำหลักที่เพิ่มความเข้าใจ และต้องอธิบายด้วยภาพเดียวกันได้
- แบ่งตามจังหวะเล่าและข้อมูลใหม่ ไม่ใช่จำนวนประโยค: รวมประโยคที่ใช้ภาพเดียวกันได้; แยกเมื่อเปลี่ยนประเด็น กลไก สถานที่ เวลา หรือจำเป็นต้องใช้ภาพอธิบายต่างกัน
- ห้ามแยกเพื่อเพิ่มจำนวนภาพ หรือรวมหลายประเด็นจนภาพสื่อไม่ชัด; เลี่ยงภาพซ้ำและการเปลี่ยนภาพที่ไม่มีเหตุผล
- 8–12 ฉากเป็นแนวทางทั่วไป: 40–50 วินาทีราว 6–8, 50–70 ราว 8–10, 70–90 ราว 9–12 ฉาก; ปรับได้ตามเนื้อหา ไม่ใช่ขั้นต่ำ/ขั้นสูงสุด
- ให้ภาพอยู่พอเข้าใจประเด็น ไม่เปลี่ยนถี่หรือค้างนานเกินเหตุ และให้จำนวนฉากสอดคล้องกับเวลาพากย์จริง ห้ามตัด/ยืดเนื้อหาเพื่อให้ได้จำนวนเป้าหมาย
- ความน่าทึ่งต้องมาจากข้อเท็จจริง ไม่บังคับจุดพีค/cliffhanger/การไต่ระดับสุดขั้ว และไม่ฝืนโยงกับชีวิตประจำวัน
- ภาษาพากย์เป็นธรรมชาติแบบผู้บรรยายสารคดี มีจังหวะเชื่อมและพัก ไม่อัดข้อมูลหรือเร้าอารมณ์ทุกประโยค
- ก่อนส่งทบทวน HOOK, ความต่อเนื่อง, ความเข้าใจง่าย, ขอบเขตหลักฐาน, การไม่พูดซ้ำ และตอนจบที่คลี่คลายต้นเรื่อง

บทพากย์:
- ความยาวตามเนื้อหา ไม่มีเกณฑ์ตัวอักษร เป้าหมายพูดจริงรวมราว 40–90 วินาที ไม่ตัดข้อเท็จจริงสำคัญเพื่อให้สั้น ไม่ยืดด้วยคำซ้ำ
- ภาษาพูดไทยเป็นธรรมชาติ เหมือนผู้บรรยายสารคดีเล่าให้คนหนึ่งคนฟัง ประโยคลื่นไหล เห็นภาพ มีจังหวะพักได้ ไม่จำเป็นต้องทำให้ทุกประโยคเป็น Hook หรือเร้าอารมณ์
- อย่าเฉลยทั้งหมดใน HOOK และอย่ากั๊กคำตอบนาน ให้มีความคืบหน้าหรือคำตอบย่อยทุก 1-2 ฉาก
- ตัวเลขทศนิยม หน่วย และตัวย่อวิทยาศาสตร์ใน narration เขียนเป็นคำอ่านไทย (37.2 = “สามสิบเจ็ดจุดสอง”, CO₂ = “คาร์บอนไดออกไซด์”); ใน image_prompt ใช้ตัวเลขได้
{kw_rule}
ภาพ (ทุกฉากต้องมีฟิลด์เหล่านี้):
- image_prompt: ภาษาอังกฤษ แนวตั้ง 9:16 ตรง narration มีจุดโฟกัสหลักหนึ่งจุด
- camera_angle: wide_establishing | medium | close_up | macro | top_down | low_angle | side_profile | over_shoulder | three_quarter เลือกตามข้อมูลที่ต้องสื่อ ไม่วนตามเลขฉาก
- color_mood: โทนสีน้ำพาสเทลสั้นๆ ให้ต่อเนื่องทั้งคลิป (ครีมอุ่น/มิ้นต์ ฯลฯ) ยกเว้นฉากอวกาศหรือใต้ดินที่เนื้อหาบังคับให้มืด
- visual_continuity: เชื่อมกับฉากก่อนอย่างไร (ฉากแรก = establishing/เปิดเรื่อง) ฉากต่อเนื่องรักษาสถานที่ เวลา ทิศทาง ตำแหน่งวัตถุ ถ้าเปลี่ยนให้ระบุการเปลี่ยนผ่าน
- character_action: เมื่อมี OZONE/ORBI ระบุท่าทางที่สัมพันธ์กับสิ่งที่อธิบาย (ชี้ สังเกต ทดลอง มองตาม สงสัย) เปลี่ยนท่าไม่ซ้ำทุกฉาก
- has_living: true เมื่อมีคน สัตว์ แมลง หรือสิ่งมีชีวิตขนาดเล็ก; false เมื่อไม่มี (รวมวัตถุ สถานที่ ปรากฏการณ์ ดวงดาว เซลล์ อวัยวะ โมเลกุล ภาพตัดขวาง)
- รูปร่างจริงเสมอ: วัตถุ ปรากฏการณ์ และสิ่งมีชีวิตอื่นคงรูปร่าง สัดส่วน วัสดุ โครงสร้าง จำนวนอวัยวะตามจริง ห้ามทำเป็นตุ๊กตา ก้อนกลม หรือรูปทรงแฟนตาซี (เฉพาะ OZONE/ORBI เป็น chibi ตามภาพอ้างอิง); ทุกอย่างใช้สีน้ำพาสเทล แสงนุ่ม พื้นผิวกระดาษ
{char_rule}{image_rules}

ตอบเป็น JSON เท่านั้น ห้ามมีข้อความนอก JSON ใช้โครงสร้างนี้:
{{"topic":"หัวข้อสั้นๆ", "title":"ชื่อคลิป", "description":"คำอธิบายใต้คลิป", "hashtags":["#แฮชแท็ก"], "source_hint":[],
  "scenes":[{{"id":1, "narration":"ข้อความพากย์",{kw_field} "has_living":true,{char_field} "camera_angle":"wide_establishing", "color_mood":"warm cream and mint pastel", "visual_continuity":"Opening establishing view", "character_action":"OZONE introduces the main subject; ORBI looks curious", "image_prompt":"..."}}]}}"""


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


def norm(t: str) -> str:
    return re.sub(r"\s+", "", str(t)).lower()


SIMILAR_TOPIC_RATIO = float(os.getenv("SIMILAR_TOPIC_RATIO", "0.75"))


def similar_topic(a: str, b: str) -> bool:
    """v6.1: หัวข้อซ้ำแบบตรงตัว, ครอบคลุมกัน (ข้อความสั้นอยู่ในข้อความยาว >= 8 ตัวอักษร) หรือคล้ายกันมาก"""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 8 and short in long_:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= SIMILAR_TOPIC_RATIO


GENERIC_IDENTITY_HEADS = {
    "bird", "animal", "creature", "character", "person", "man", "woman", "child", "boy", "girl",
    "insect", "bug", "fish", "plant", "tree", "flower", "thing", "object", "mammal", "reptile",
    "men", "women", "people", "persons", "children", "kids", "humans", "group", "crowd",
}


def identity_head(identity: str) -> str:
    """ชื่อชนิดช่วงต้นของ identity (ก่อนวงเล็บ/จุลภาค) ตัดคำนำหน้า a/an/the"""
    head = re.split(r"[(,;:]", identity, maxsplit=1)[0].strip().lower()
    return re.sub(r"^(a|an|the)\s+", "", head).strip()


def is_generic_head(head: str) -> bool:
    """True ถ้าชื่อชนิดกว้างเกินไป เช่น 'bird', 'small bird', 'bird with colorful feathers'"""
    words = head.split()
    if not words:
        return True
    if len(words) <= 2 and any(w in GENERIC_IDENTITY_HEADS for w in words):
        return True
    return words[0] in GENERIC_IDENTITY_HEADS and len(words) > 1 and words[1] in {"with", "that", "which", "having", "who"}


# v4.2: IDENTITY LOCK ของสิ่งไม่มีชีวิตห้ามมีหน้าตา/แขนขา (ถ้าพบ -> ให้ AI เขียนบทใหม่ผ่านระบบ retry เดิม)
NONLIVING_HEAD_WORDS = {
    "brain", "cell", "cells", "neuron", "neurons", "molecule", "molecules", "atom", "atoms", "protein", "organ",
    "heart", "lung", "lungs", "kidney", "liver", "stomach", "moon", "sun", "planet", "star", "cloud", "rock",
    "crystal", "mineral", "machine", "robot", "tool", "building", "house", "car", "ship", "boat", "cup", "mug",
    "clock", "book", "key", "gear", "droplet", "drop", "wave", "mountain", "volcano", "tower", "bridge",
    "map", "bicycle", "bike", "train", "watch", "earth", "comet", "galaxy",
}
_NL_ALT = "|".join(sorted((re.escape(w) for w in NONLIVING_HEAD_WORDS), key=len, reverse=True))
_FACE_ALT = r"(?:eyes?|eyelashes|cheeks?|mouths?|smil\w*|grin\w*|lips|arms?|legs?|faces?|facial)"
# v4.4: ฉากที่มีสิ่งมีชีวิต (has_living=true) ตัวละครมีหน้าตาได้ แต่ถ้าประโยคเดียวกันผูกหน้าตาเข้ากับวัตถุ -> ปฏิเสธ
# (heuristic: "<วัตถุ> with ... eyes", "<วัตถุ>'s face", "smiling <วัตถุ>")
_OBJECT_FACE_RES = [
    re.compile(rf"\b(?:{_NL_ALT})s?\b(?:\W+\w+){{0,4}}?\W+(?:with|has|have|having|showing)\W+(?:\w+\W+){{0,3}}?{_FACE_ALT}\b", re.I),
    re.compile(rf"\b(?:{_NL_ALT})s?'s?\s+{_FACE_ALT}\b", re.I),
    re.compile(rf"\b(?:smiling|grinning|winking|happy|cute)\s+(?:\w+\s+)?(?:{_NL_ALT})s?\b", re.I),
]


def nonliving_with_face(ident: str) -> bool:
    head_words = set(identity_head(ident).replace("-", " ").split())
    return bool(head_words & NONLIVING_HEAD_WORDS) and has_face_words(ident)


def object_with_face(text: str) -> bool:
    """ฉากมีสิ่งมีชีวิต: True ถ้าประโยคใดผูกหน้าตา/แขนขาเข้ากับวัตถุไม่มีชีวิต"""
    for sentence in re.split(r"[.;!?,\n]+", str(text)):  # v4.7: ตัดที่จุลภาคด้วย กัน "moon with craters, eyes wide" ถูกอ่านเป็นดวงจันทร์มีตา
        if any(rx.search(sentence) for rx in _OBJECT_FACE_RES):
            return True
    return False


def check_scene_faces(i: int, s: dict, has_living: bool) -> list[str]:
    """v4.4: ตรวจ image_prompt ทั้งฉาก (รวมบรรทัด IDENTITY LOCK) ไม่ให้วัตถุไม่มีชีวิตมีหน้าตา/แขนขา"""
    img = str(s.get("image_prompt", ""))
    if not has_living:
        if has_face_words(img):
            return [
                f"ฉาก {i}: has_living เป็น false แต่ image_prompt มีคำเกี่ยวกับหน้าตา/แขนขา/kawaii (eyes, face, mouth, cheeks, smile, arms, legs ฯลฯ) "
                "ให้เขียนใหม่โดยไม่ทำให้วัตถุไม่มีชีวิตมีหน้าตาหรือแขนขา และบรรยายรูปร่าง วัสดุ และโครงสร้างจริงด้วยสีน้ำพาสเทล "
                "หรือถ้าในภาพมีสิ่งมีชีวิตจริงให้ตั้ง has_living เป็น true"
            ]
        return []
    if object_with_face(img):
        return [
            f"ฉาก {i}: image_prompt ทำให้วัตถุหรือสิ่งไม่มีชีวิตมีหน้าตา/แขนขา ให้เฉพาะตัวละครที่มีชีวิตมีหน้าตา "
            "ส่วนวัตถุรอบข้างต้องคงรูปทรงจริง สัดส่วน และโครงสร้างตามธรรมชาติ ใช้สีน้ำพาสเทล และไม่เอ่ยถึงหน้าตาของวัตถุ"
        ]
    return []


def check_identities(scenes: list) -> list[str]:
    """ตรวจ IDENTITY LOCK: รูปแบบ [..] ครบ ไม่เป็นคำกว้าง และตัวเดียวกันต้องมีข้อความเหมือนกันทุกฉาก"""
    errs = []
    seen: dict[str, tuple[int, str]] = {}
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            continue
        prompt = str(s.get("image_prompt", ""))
        if not re.search(r"IDENTITY\s+LOCK", prompt, re.I):
            continue
        if not re.search(r"IDENTITY\s+LOCK\s*:\s*\[[^\]\n]+\]", prompt, re.I):
            errs.append(f"ฉาก {i}: IDENTITY LOCK ต้องอยู่ในรูป IDENTITY LOCK: [คำอธิบาย] เป็นบรรทัดแยก")
            continue
        for ident in extract_identities(prompt):
            head = identity_head(ident)
            if len(ident) < 25 or is_generic_head(head):
                errs.append(f"ฉาก {i}: IDENTITY LOCK กว้างหรือสั้นเกินไป ('{ident[:40]}') ต้องขึ้นต้นด้วยชื่อชนิดที่ชัดเจน")
                continue
            if nonliving_with_face(ident):
                errs.append(f"ฉาก {i}: IDENTITY LOCK ของสิ่งไม่มีชีวิต ('{ident[:40]}') ห้ามมีตา แก้ม ปาก แขนขา หรือความน่ารัก ให้บรรยายรูปทรง สี วัสดุตามจริง")
                continue
            if head in seen:
                first_scene, first_text = seen[head]
                if first_text != ident:
                    errs.append(f"ฉาก {i}: IDENTITY LOCK ของ '{head}' ไม่เหมือนฉาก {first_scene} (ต้องคัดลอกคำต่อคำ)")
            else:
                seen[head] = (i, ident)
    return errs


def check_scene_characters(i: int, s: dict, img: str) -> list[str]:
    """(v4.7) ตรวจฟิลด์ characters ของฉาก; ตั้ง s["characters"] เป็นรหัสที่ถูกต้อง (ปิดระบบ = ลิสต์ว่าง)"""
    if not CHARACTERS_ENABLED:
        s["characters"] = []
        return []
    raw = raw_character_items(s.get("characters"))
    ids = normalize_characters(raw)
    errs = []
    unknown = [x for x in raw if x not in CHARACTERS]
    if unknown:
        errs.append(f"ฉาก {i}: characters มีรหัสที่ไม่รู้จัก {unknown} ใช้ได้เฉพาะ {list(CHARACTERS)} (ไม่มีตัวละคร = [])")
    s["characters"] = ids
    for cid in ids:
        name = CHARACTERS[cid]["name"]
        if not re.search(rf"\b{re.escape(name)}\b", img, re.I):
            errs.append(f"ฉาก {i}: characters มี '{cid}' แต่ image_prompt ไม่ได้เรียกชื่อ {name} ตรงๆ ให้เขียนท่าทาง สีหน้า ตำแหน่งของ {name} ในฉากนี้")
    if ids:
        banned = {"robot"} | {c["name"].lower() for c in CHARACTERS.values()}
        for ident in extract_identities(img):
            if banned & set(re.findall(r"[a-z]+", identity_head(ident))):
                errs.append(f"ฉาก {i}: ห้ามใส่ IDENTITY LOCK ของตัวละครประจำ ('{ident[:40]}') ระบบใส่รูปลักษณ์ให้เองจากภาพอ้างอิง")
    return errs


PUNCT_HOOK = " ,.?!…\"'“”"
HOOK_GREETING_RE = re.compile(r"สวัสดี|ยินดีต้อนรับ|วันนี้เรา|วันนี้ผม|วันนี้เรามา|ยินดีที่ได้|ขอต้อนรับ")


def check_hook(scenes: list) -> list[str]:
    """ตรวจ HOOK ฉากแรกให้มีเนื้อหา กระชับ และไม่ทักทาย โดยไม่บังคับวลีหรือรูปแบบประโยค"""
    if not scenes or not isinstance(scenes[0], dict):
        return []
    text = re.sub(r"\s+", " ", str(scenes[0].get("narration", ""))).strip()
    if not text:
        return ["ฉากที่ 1: HOOK ต้องไม่ว่าง"]
    errs = []
    if HOOK_GREETING_RE.search(text):
        errs.append("ฉากที่ 1: ห้ามทักทายหรือแนะนำตัว ให้เปิดด้วยประเด็นของเรื่องทันที")
    if len(text) > HOOK_MAX_CHARS:
        errs.append(f"ฉากที่ 1: HOOK ยาว {len(text)} ตัวอักษร ต้องไม่เกิน {HOOK_MAX_CHARS} ตัวอักษรรวมทั้งหมด ให้ตัดให้กระชับ")
    return errs


def check_placements(scenes: list) -> list[str]:
    """(v5.2) ตรวจ placement: ค่าถูกต้อง (hero_center | bottom_left), hero_center ใช้ได้เฉพาะฉากที่ 1 และฉากที่ 1 ที่มีตัวละครต้องเป็น hero_center,
    image_prompt ไม่มีมุมขวาล่าง; ตั้ง s["placement"] เป็นค่าที่ถูกต้อง (ไม่มีตัวละคร = "")
    v5.2: เอากฎ "ห้ามซ้ำกับฉากก่อนหน้า" ออก เพราะฉากอื่นเหลือ bottom_left ตำแหน่งเดียว"""
    if not CHARACTERS_ENABLED:
        return []
    errs = []
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            continue
        if not s.get("characters"):
            s["placement"] = ""
            continue
        raw = str(s.get("placement") or "").strip().lower().replace("-", "_").replace(" ", "_")
        if raw not in PLACEMENTS:
            errs.append(f"ฉาก {i}: placement '{raw}' ไม่ถูกต้อง ใช้ได้เฉพาะ {list(PLACEMENTS)}")
        elif raw == "hero_center" and i != 1:
            errs.append(f"ฉาก {i}: hero_center ใช้ได้เฉพาะฉากที่ 1 ฉากนี้ให้ใช้ bottom_left")
        pl = normalize_placement(raw, i)
        s["placement"] = pl
        if i == 1 and pl != "hero_center":
            errs.append("ฉากที่ 1: เมื่อมีตัวละคร ต้องใช้ placement แบบ hero_center (ใหญ่ เห็นหน้าชัด)")
        if BOTTOM_RIGHT_RE.search(str(s.get("image_prompt", ""))):
            errs.append(f"ฉาก {i}: image_prompt มีตำแหน่งมุมขวาล่าง ห้ามวางตัวละครหรือจุดสำคัญที่มุมนั้น (เป็นที่ของปุ่มแพลตฟอร์ม)")
    return errs


def validate(d: dict, used_topics: list[str]) -> list[str]:
    """คืนรายการข้อผิดพลาด (ว่าง = ผ่าน)"""
    errs = []
    if not isinstance(d, dict):
        return ["ผลลัพธ์ไม่ใช่ JSON object"]
    for k in ("topic", "title"):
        if not d.get(k):
            errs.append(f"ขาดฟิลด์ {k}")
    if "scenes" not in d:
        errs.append("ขาดฟิลด์ scenes")
    if d.get("topic"):
        dup = next((t for t in used_topics if similar_topic(d["topic"], t)), None)
        if dup:
            errs.append(f"หัวข้อ '{d['topic']}' ซ้ำหรือใกล้เคียงกับ '{dup}' ที่เคยใช้แล้ว ให้เลือกเรื่องอื่น")
    scenes = d.get("scenes") or []
    if not isinstance(scenes, list) or not scenes:
        errs.append("scenes ต้องเป็นลิสต์ที่มีอย่างน้อย 1 ฉาก")
        return errs
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            errs.append(f"ฉาก {i}: รูปแบบไม่ถูกต้อง")
            continue
        if not str(s.get("narration", "")).strip():
            errs.append(f"ฉาก {i}: narration ว่าง")
        angle = str(s.get("camera_angle", "")).strip().lower()
        if angle not in VALID_ANGLES:
            print(f"WARNING: ฉาก {i}: camera_angle ไม่ถูกต้อง/ไม่มี -> ใช้ medium")
            s["camera_angle"] = "medium"
        for field, fallback in (("color_mood", "warm cream and mint pastel"), ("visual_continuity", "Maintain continuity with the established subject and setting"), ("character_action", "")):
            if not isinstance(s.get(field), str):
                s[field] = fallback
        img = str(s.get("image_prompt", "")).strip()
        if len(img) < 15:
            errs.append(f"ฉาก {i}: image_prompt สั้นเกินไป")
        # v4.4: has_living ต่อฉาก (AI ระบุเอง) ถ้าไม่มี/อ่านไม่ได้ ใช้การมี IDENTITY LOCK เป็นตัวสำรอง ไม่ปฏิเสธทั้งบท
        has_living = coerce_bool(s.get("has_living"))
        if has_living is None:
            has_living = bool(extract_identities(img))
            print(f"WARNING: ฉาก {i}: has_living หายไปหรือไม่ถูกต้อง -> ใช้ผลจาก IDENTITY LOCK ({has_living})")
        char_errs = check_scene_characters(i, s, img)
        errs.extend(char_errs)
        if s["characters"]:
            has_living = True  # v4.7: ฉากที่มีตัวละครประจำเป็นฉากมีชีวิตเสมอ
        s["has_living"] = has_living
        errs.extend(check_scene_faces(i, s, has_living))
        s["id"] = i
        if KEYWORDS_ENABLED:
            # v3.9: keywords ต้องเป็นข้อความที่อยู่ใน narration ตรงตัว ไม่ถูกต้อง -> ตัดคำนั้นทิ้ง + WARNING (ไม่ปฏิเสธทั้งบท)
            narr = str(s.get("narration", ""))
            raw_kws = s.get("keywords") or []
            if isinstance(raw_kws, str):
                raw_kws = [raw_kws]
            clean = []
            for k in raw_kws if isinstance(raw_kws, list) else []:
                k = str(k).strip()
                if 2 <= len(k) <= KEYWORD_MAX_CHARS and k in narr and k not in KEYWORD_STOPWORDS and k not in clean:
                    clean.append(k)
                else:
                    print(f"WARNING: ฉาก {i}: keyword '{k}' ไม่อยู่ใน narration ตรงตัว/ไม่เหมาะ -> ตัดทิ้ง")
            s["keywords"] = clean[:2]
    errs.extend(check_identities(scenes))
    errs.extend(check_hook(scenes))
    errs.extend(check_placements(scenes))
    return errs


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


def with_feedback(prompt: str, errs: list[str]) -> str:
    """ถ้ารอบก่อนไม่ผ่าน ให้ต่อท้าย prompt ด้วยรายการข้อผิดพลาด เพื่อให้โมเดลแก้ตรงจุด (ไม่ใช่ส่งซ้ำเฉยๆ)"""
    if not errs:
        return prompt
    lines = "\n".join(f"- {e}" for e in errs[:8])
    return (
        prompt
        + "\n\nคำตอบรอบก่อนไม่ผ่านการตรวจด้วยเหตุผลต่อไปนี้ แก้ให้ครบทุกข้อ แล้วตอบเป็น JSON ฉบับสมบูรณ์ใหม่ทั้งหมด:\n"
        + lines
    )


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

    for name, model, fn in providers:
        last_errs: list[str] = []  # ข้อผิดพลาดรอบก่อน ส่งกลับให้โมเดลแก้ (v3.6) รีเซ็ตเมื่อเปลี่ยนโมเดล
        for attempt in range(1, 4):
            try:
                raw = fn(with_feedback(prompt, last_errs), model)
                try:
                    data = parse(raw)
                except json.JSONDecodeError as je:
                    last_errs = [f"คำตอบไม่ใช่ JSON ที่ถูกต้อง ({je.msg}) ต้องตอบเป็น JSON อย่างเดียว"]
                    raise
                errs = validate(data, all_history)
                if not errs:
                    clean_post_info(data)
                    write_post_info(data)
                    data["provider"] = name
                    data["model"] = model
                    (OUT / "script.json").write_text(
                        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    total = sum(len(s["narration"].strip()) for s in data["scenes"])
                    print(f"OK ({name}:{model}) หัวข้อ: {data['topic']} | {len(data['scenes'])} ฉาก | {total} ตัวอักษร (ไม่มีเกณฑ์ผ่าน/ไม่ผ่านตามจำนวนตัวอักษร)")
                    return
                last_errs = errs
                print(f"[{name}:{model}] รอบ {attempt}: บทไม่ผ่านการตรวจ -> {errs}")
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
