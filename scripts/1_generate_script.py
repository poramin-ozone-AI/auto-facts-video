"""ขั้น 1: สร้างบทความรู้แปลกๆ + แบ่งฉาก -> output/script.json (v6.7 Visual Intent)

ผู้ให้บริการ: Gemini (หลัก, ลองหลายรุ่นตามลำดับ) -> Groq (สำรอง) ทั้งคู่มี free tier
Secrets: GEMINI_API_KEY (จำเป็น), GROQ_API_KEY (แนะนำเป็นตัวสำรอง)
ตัวแปร env ที่ปรับได้:
  - GEMINI_MODEL            (ค่าเริ่มต้น: gemini-3.8-flash)
  - GEMINI_FALLBACK_MODELS  (ค่าเริ่มต้น: gemini-3.6-flash,gemini-3.5-flash-lite  คั่นด้วยจุลภาค)
  - GROQ_MODEL              (ค่าเริ่มต้น: openai/gpt-oss-120b)
  - CHARACTERS_ENABLED      (ค่าเริ่มต้น: 1; v4.7) เปิด/ปิดตัวละครประจำคลิป OZONE + ORBI (ปิด = ไม่ขอฟิลด์ characters และไม่ส่งภาพอ้างอิง)
  - จำนวนฉาก: 8–12 ฉากเป็นแนวทางทั่วไป ไม่ใช่โควตา; ปรับตามเนื้อหาและเวลาพากย์จริง รวมฉากเมื่อภาพเดียวสื่อได้ครบ และแยกเมื่อมีประเด็น/ภาพใหม่ที่จำเป็น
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
    """คืนกฎตัวละครและฟิลด์ JSON; ปิด CHARACTERS_ENABLED แล้วไม่ส่งทั้งคู่"""
    if not CHARACTERS_ENABLED:
        return "", ""
    o, r = CHARACTERS["ozone"]["name"], CHARACTERS["robot"]["name"]
    rule = (
        f"- ตัวละคร: {o} (เด็กชายนักสำรวจชุดอวกาศ) และ {r} (หุ่นยนต์ลอยตัวกลม) ระบบแนบภาพอ้างอิงและกำหนดรูปลักษณ์เอง "
        "ไม่ต้องบรรยายหน้าตา/ชุด และไม่ต้องใส่ IDENTITY LOCK ให้สองตัวนี้\n"
        "- ทุกฉากมี characters เป็นลิสต์ของ ozone/robot หรือ [] ใช้เฉพาะเมื่อช่วยให้เข้าใจเรื่องหรือเพิ่มบริบทจริง ๆ; "
        "ฉากที่วัตถุ/โครงสร้าง/กระบวนการต้องเด่น ให้ใช้ [] ห้ามใส่ตัวละครเพียงเพื่อให้ภาพมีตัวละคร\n"
        f"- เมื่อใช้ ให้เรียก {o}/{r} ด้วยชื่อตรงตัวใน image_prompt (ห้ามใช้คำว่า robot) ระบุท่าทาง การกระทำ ตำแหน่งตาม narration; "
        "ห้ามเพิ่มข้อเท็จจริง วัตถุ หรือเหตุการณ์ที่บทไม่พูดถึง และห้ามถือสิ่งของที่บทไม่กล่าวถึง (ท่า: ชี้ ดู ประหลาดใจ ยืนมอง)\n"
        f"- {r} มีได้ตัวเดียว ลอยกลางอากาศ สีหน้าเขียนเป็น \"{r}'s screen shows ...\" เน้นสงสัยแบบนักสำรวจ "
        "(curious wide round eyes, head tilted) เปลี่ยนเมื่อบทต้องการชัดเจน; narration เป็นเสียงผู้บรรยายคนเดียว ตัวละครไม่มีบทพูด\n"
        "- ทุกฉากที่มีตัวละครเลือก placement: ฉาก 1 = hero_center (ตัวละครอยู่ใกล้กลางภาพ แต่เป็นตัวประกอบ เล็กกว่าวัตถุหลักเสมอ ห้ามบังหรือแย่งจุดโฟกัส); ฉากอื่น = bottom_left "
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
        "- จุดสนใจเดียว ลดสิ่งรบกวน; พื้นผิว ป้าย ใบเรือ โล่ ผนัง และฉากหลังเป็นพื้นเรียบสะอาดไม่มีตัวหนังสือ โลโก้ ลายน้ำ หรือกรอบ (เขียนใน image_prompt เชิงบวก เช่น \"blank smooth sign\")\n"
        "- ข้อความในภาพมีข้อยกเว้นเดียว: สัญลักษณ์/สูตรวิทยาศาสตร์ที่ narration กล่าวถึงและจำเป็นต่อความเข้าใจ เช่น O₂, CO₂, H₂O (ไม่เขียนตัวเลข คำ หรือประโยคอื่นบนภาพ); ข้อความอื่นไม่มีฟิลด์ให้ใส่และระบบไม่เรนเดอร์ให้\n"
        "- ภาพต้องแทนสิ่งที่ narration กำลังกล่าวถึงโดยตรง ไม่ใช้ภาพบรรยากาศหรือวัตถุเชิงเปรียบเทียบแทนวัตถุจริง เว้นแต่ narration อธิบายอุปมาโดยตรง\n"
        "- กำหนด visual_intent ให้เลือก object_focus / scientific_illustration / cross_section / process_visualization / scale_comparison / environmental_context ตามหน้าที่ของภาพ\n"
        "- ระบุ main_subject เป็นวัตถุ/แนวคิดหลักหนึ่งอย่าง, visual_action เป็นการกระทำที่ต้องเห็น และ must_show เป็นองค์ประกอบจำเป็น 1–4 รายการ; ห้ามเติมข้อเท็จจริงที่ narration ไม่ได้กล่าว\n"
        "- วัตถุหลักต้องมีขนาดเด่น อ่านรูปทรงออกในจอมือถือ รายละเอียดรองไม่แย่งจุดสนใจ และองค์ประกอบสนับสนุนไม่เกิน 3 อย่าง เว้นแต่ภาพอธิบายโครงสร้างจำเป็นต้องมีมากกว่า\n"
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
        "(ไม่ใช่คำกว้างอย่าง bird) ตามด้วยสี ลวดลาย สัดส่วน จุดเด่น แล้วคัดลอกคำต่อคำทุกฉาก "
        "เปลี่ยนได้เฉพาะท่าทาง กิจกรรม มุมกล้อง สภาพแวดล้อม; สิ่งใหม่ใช้ lock ใหม่; ใช้กับกลุ่มคน/สัตว์ได้; "
        "ของไม่มีชีวิตบรรยายเฉพาะรูปทรง สี วัสดุ ลวดลาย; แต่ละฉากบรรยายครบในตัว ห้ามใช้ \"same as previous image\"\n"
        "- ไม่ใช้เครื่องหมายคำพูดหรือบอลลูนคำพูดในภาพ; ป้าย ใบเรือ โล่ และผนังเป็นพื้นผิวเปล่า (ยกเว้นสัญลักษณ์/สูตรวิทยาศาสตร์ตามกฎข้อความด้านบน)"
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


PROMPT = """คุณเป็นนักเขียนบทคลิปสั้นภาษาไทยแนว "ความรู้แปลกๆ ที่คนส่วนใหญ่ไม่รู้" เล่าแบบนักสำรวจที่พาคนดูค้นพบความลับทีละขั้น เข้าใจง่าย น่าเชื่อถือ

ประวัติ 60 หัวข้อล่าสุด (ห้ามซ้ำหรือเปลี่ยนชื่อ/มุมเล่า):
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
- HOOK จบใน 3–5 วินาที ไม่เกิน {hook_max} ตัวอักษร; เน้นประโยคเดียว
- เลือกมุมดึงดูดตามเรื่อง (ปริศนา/ขัดแย้ง/ค้นพบ/ผลกระทบ/ประหลาดใจ)
- สร้าง Curiosity Gap ที่มีคำตอบในคลิป
- ภาพฉาก 1 สื่อประเด็น HOOK ชัดเจน
- HOOK ต้องจริง ไม่เกินจริงหรือขู่
- ฉาก 2 รับช่วง HOOK ทันทีด้วยคำตอบ เบาะแส หรือบริบทใหม่ ไม่เกริ่นซ้ำ
- เลือกโครงเรื่องตามหัวข้อ: Mystery, Discovery, Cause & Effect, Contrast, Documentary หรือ Hidden Mechanism; ไม่ใช้แม่แบบเดียวทุกคลิป
- ลำดับเรื่องยืดหยุ่น: เบาะแส → คำอธิบาย/หลักฐาน → มุมมองใหม่ → จุดสำคัญ → Payoff; ไม่บังคับ Big Reveal/หักมุม หากไม่มีให้จบด้วย insight ที่มีคุณค่า
- ฉากกลางต้องต่อยอดกันเป็นเรื่องเดียว ไม่ใช่รายการข้อเท็จจริงแยกส่วน
- อธิบาย What (เกิดอะไร), Why/How (ทำไม/อย่างไร), So what (สำคัญอย่างไร) เท่าที่หลักฐานตอบได้; ศัพท์ยากแปลเป็นไทยง่ายๆ และเปรียบเทียบได้เมื่อมีฐานรองรับ
- หนึ่งฉาก = หนึ่งประเด็น/ภาพจำหลักที่เพิ่มความเข้าใจ และต้องอธิบายด้วยภาพเดียวกันได้
- แบ่งตามจังหวะเล่าและข้อมูลใหม่ ไม่ใช่จำนวนประโยค: รวมประโยคที่ใช้ภาพเดียวกันได้; แยกเมื่อเปลี่ยนประเด็น กลไก สถานที่ เวลา หรือจำเป็นต้องใช้ภาพอธิบายต่างกัน
- ห้ามแยกเพื่อเพิ่มจำนวนภาพ หรือรวมหลายประเด็นจนภาพสื่อไม่ชัด; เลี่ยงภาพซ้ำและการเปลี่ยนภาพที่ไม่มีเหตุผล
- 8–12 ฉากเป็นแนวทางทั่วไป: 40–50 วินาทีราว 6–8, 50–70 ราว 8–10, 70–90 ราว 9–12 ฉาก; ปรับได้ตามเนื้อหา ไม่ใช่ขั้นต่ำ/ขั้นสูงสุด
- ให้ภาพอยู่พอเข้าใจประเด็น ไม่เปลี่ยนถี่หรือค้างนานเกินเหตุ และให้จำนวนฉากสอดคล้องกับเวลาพากย์จริง ห้ามตัด/ยืดเนื้อหาเพื่อให้ได้จำนวนเป้าหมาย
- ความน่าทึ่งต้องมาจากข้อเท็จจริง ไม่บังคับจุดพีค/cliffhanger/การไต่ระดับสุดขั้ว และไม่ฝืนโยงกับชีวิตประจำวัน
- ภาษาพากย์เป็นธรรมชาติแบบผู้บรรยายสารคดี มีจังหวะเชื่อมและพัก ไม่อัดข้อมูลหรือเร้าอารมณ์ทุกประโยค
- ก่อนส่งทบทวน HOOK, ความต่อเนื่อง, ความเข้าใจง่าย, ขอบเขตหลักฐาน, การไม่พูดซ้ำ และตอนจบที่คลี่คลายต้นเรื่อง
- ระบบไม่ตรวจและไม่ส่งกลับให้แก้ ผู้ใช้ตรวจเองก่อนโพสต์ จึงต้องทำให้ถูกตั้งแต่ครั้งแรก: หัวข้อไม่ซ้ำรายการด้านบน, HOOK ไม่เกิน {hook_max} ตัวอักษร ไม่ทักทาย และเปิดประเด็นชัดเจน, ใช้ชื่อตัวละครตรงตัวและไม่ใส่ IDENTITY LOCK ให้ตัวละคร, hero_center เฉพาะฉาก 1, IDENTITY LOCK เป็นบรรทัดแยกรูป `IDENTITY LOCK: [..]` และคัดลอกเหมือนเดิมทุกฉาก, วัตถุ/ปรากฏการณ์ไม่มีหน้าตา แขนขา

บทพากย์:
- ความยาวตามเนื้อหา ไม่มีเกณฑ์ตัวอักษร เป้าหมายพูดจริงรวมราว 40–90 วินาที ไม่ตัดข้อเท็จจริงสำคัญเพื่อให้สั้น ไม่ยืดด้วยคำซ้ำ
- ภาษาพูดไทยเป็นธรรมชาติ เหมือนผู้บรรยายสารคดีเล่าให้คนหนึ่งคนฟัง ประโยคลื่นไหล เห็นภาพ มีจังหวะพักได้ ไม่จำเป็นต้องทำให้ทุกประโยคเป็น Hook หรือเร้าอารมณ์
- อย่าเฉลยทั้งหมดใน HOOK และอย่ากั๊กคำตอบนาน ให้มีความคืบหน้าหรือคำตอบย่อยทุก 1-2 ฉาก
- ตัวเลขทศนิยม หน่วย และตัวย่อวิทยาศาสตร์ใน narration เขียนเป็นคำอ่านไทย (37.2 = “สามสิบเจ็ดจุดสอง”, CO₂ = “คาร์บอนไดออกไซด์”); ใน image_prompt ใช้ตัวเลขได้
{kw_rule}
ภาพ (ทุกฉากต้องมีฟิลด์เหล่านี้):
- image_prompt: ภาษาอังกฤษ แนวตั้ง 9:16 ตรง narration มีจุดโฟกัสหลักหนึ่งจุด
- ฟิลด์ที่ส่งเข้าโมเดลภาพ ได้แก่ main_subject, visual_action, must_show, color_mood, visual_continuity, character_action ต้องเขียนเป็นภาษาอังกฤษทั้งหมด (ห้ามมีอักษรไทย) ขณะที่ narration เป็นไทย
- camera_angle: wide_establishing | medium | close_up | macro | top_down | low_angle | side_profile | over_shoulder | three_quarter เลือกตามข้อมูลที่ต้องสื่อ ไม่วนตามเลขฉาก
- color_mood: โทนสีน้ำพาสเทลสั้นๆ ให้ต่อเนื่องทั้งคลิป (ครีมอุ่น/มิ้นต์ ฯลฯ) ยกเว้นฉากอวกาศหรือใต้ดินที่เนื้อหาบังคับให้มืด
- visual_continuity: เชื่อมกับฉากก่อนอย่างไร (ฉากแรก = establishing/เปิดเรื่อง) ฉากต่อเนื่องรักษาสถานที่ เวลา ทิศทาง ตำแหน่งวัตถุ ถ้าเปลี่ยนให้ระบุการเปลี่ยนผ่าน
- character_action: เมื่อมี OZONE/ORBI ระบุท่าทางที่สัมพันธ์กับสิ่งที่อธิบาย (ชี้ สังเกต ทดลอง มองตาม สงสัย) เปลี่ยนท่าไม่ซ้ำทุกฉาก
- has_living: true เมื่อมีคน สัตว์ แมลง หรือสิ่งมีชีวิตขนาดเล็ก; false เมื่อไม่มี (รวมวัตถุ สถานที่ ปรากฏการณ์ ดวงดาว เซลล์ อวัยวะ โมเลกุล ภาพตัดขวาง)
- รูปร่างจริงเสมอ: วัตถุ ปรากฏการณ์ และสิ่งมีชีวิตอื่นคงรูปร่าง สัดส่วน วัสดุ โครงสร้าง จำนวนอวัยวะตามจริง ห้ามทำเป็นตุ๊กตา ก้อนกลม หรือรูปทรงแฟนตาซี (เฉพาะ OZONE/ORBI เป็น chibi ตามภาพอ้างอิง); ทุกอย่างใช้สีน้ำพาสเทล แสงนุ่ม พื้นผิวกระดาษ
{char_rule}{image_rules}

ตอบเป็น JSON เท่านั้น ห้ามมีข้อความนอก JSON ใช้โครงสร้างนี้:
{{"topic":"หัวข้อสั้นๆ", "title":"ชื่อคลิป", "description":"คำอธิบายใต้คลิป", "hashtags":["#แฮชแท็ก"], "source_hint":[],
  "scenes":[{{"id":1, "narration":"ข้อความพากย์",{kw_field} "has_living":true,{char_field} "visual_intent":"object_focus", "main_subject":"the single main object or concept, in English", "visual_action":"the action that must be visible, in English", "must_show":["essential visible element, in English"], "camera_angle":"wide_establishing", "color_mood":"warm cream and mint pastel", "visual_continuity":"Opening establishing view", "character_action":"OZONE introduces the main subject; ORBI looks curious", "image_prompt":"..."}}]}}"""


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
