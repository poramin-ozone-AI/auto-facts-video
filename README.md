# Auto Facts Video v6.3 — คลิปความรู้แปลกๆ อัตโนมัติ (ฟรี 100%)

สร้างวิดีโอสั้นภาษาไทย **1080×1920 (9:16)** วันละ 1 คลิปบน **GitHub Actions** ด้วย Free Tier เท่านั้น ความยาวและจำนวนฉากปรับตามเนื้อหา (เป้าหมายพูดจริง ~40–90 วินาที) ผู้ใช้ดาวน์โหลดไฟล์จาก Artifacts แล้วตรวจและโพสต์เอง

> **กฎเรื่องค่าใช้จ่าย:** ใช้เฉพาะบริการฟรีที่กำหนด เมื่อโควตาเต็มให้หยุดหรือใช้ทางเลือกฟรีที่ระบุ ห้ามสลับไปบริการเสียเงิน และต้องปิด Billing ในบัญชีผู้ให้บริการเอง (โค้ดตรวจไม่ได้)
>
> **ขอบเขตงาน:** ห้ามเพิ่มฟีเจอร์/ขั้นตอน/QC ใหม่เอง เว้นแต่ผู้ใช้สั่ง **ภาพเป็นภาพนิ่งล้วน ไม่มีการซูม**

## Pipeline

| ขั้น | สคริปต์ | หน้าที่ |
|---|---|---|
| 0 | `0_check_models.py` | เตือนถ้าชื่อโมเดล Gemini ใน env ไม่อยู่ในรายการ API (ไม่ทำให้ล้ม) |
| 1 | `1_generate_script.py` | เขียนบท JSON: Gemini หลายรุ่น → Groq สำรอง; หมุนหมวดตามวัน; Validator + ขอบทใหม่อัตโนมัติ |
| 2 | `2_generate_voice.py` | เสียงพากย์ Gemini TTS (Orus) → edge-tts สำรองทั้งคลิป; วัดความยาวจริง |
| 3 | `3_generate_images.py` | ภาพ 720×1280 สีน้ำพาสเทลด้วย Cloudflare FLUX.2 klein 4B (ตัวเดียว ไม่มีตัวสำรอง ไม่มี QC ภาพ) |
| 4 | `4_render_video.py` | เรนเดอร์ภาพนิ่ง + ซับเบิร์น + ปรับความดัง 2-pass (-14 LUFS) → `output.mp4` |
| 5 | `5_save_history.py` | บันทึกหัวข้อที่ใช้แล้ว (หลังคลิปเต็มสำเร็จเท่านั้น) |
| 6 | `6_quality_check.py` | ตรวจ 1080×1920, 30 fps, stream; เตือนถ้ายาว > 180 วิ หรือความดังเพี้ยน |

ไฟล์อื่น: `style.py` (สไตล์ภาพ/ตัวละคร/IDENTITY LOCK), `subtitles.py` (ซับไทย + คำสำคัญสีเหลือง), `assets/characters/` (ภาพอ้างอิง OZONE/ORBI — **ต้อง commit**), `tests/` (ทดสอบออฟไลน์)

## 1. Secrets (Settings → Secrets and variables → Actions)

| Secret | ที่มา | จำเป็น |
|---|---|---|
| `GEMINI_API_KEY` | aistudio.google.com | ใช่ (บท + เสียง) |
| `GROQ_API_KEY` | console.groq.com | แนะนำ (สำรองเขียนบท) |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Cloudflare → Workers AI | ใช่ (ภาพ) |

Workflow ใช้ `contents: read` เท่านั้น ประวัติหัวข้อเก็บด้วย Actions cache ไม่ commit/push กลับ repo

## 2. ตัวแปรหลัก (บล็อก `env:` ใน `.github/workflows/daily_video.yml`)

| ตัวแปร | ค่าเริ่มต้น | หน้าที่ |
|---|---|---|
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODELS` | `gemini-3.8-flash` / `gemini-3.6-flash,gemini-3.5-flash-lite` | โมเดลเขียนบทและตัวสำรอง |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | เขียนบทสำรอง |
| `GEMINI_TTS_MODEL` / `GEMINI_VOICE` / `GEMINI_TTS_DELAY` | `gemini-3.8-flash-tts` / `Orus` / `31` | เสียงหลักและระยะเว้นระหว่างฉาก (วินาที) |
| `EDGE_VOICE` / `VOICE_RATE` / `VOICE_PITCH` | `th-TH-NiwatNeural` / `+0%` / `-2Hz` | เสียงสำรอง |
| `HOOK_MAX_CHARS` | `80` | ความยาวสูงสุดของ HOOK (ตัวอักษร) |
| `SIMILAR_TOPIC_RATIO` | `0.75` (ในโค้ด) | ความคล้ายหัวข้อที่ถือว่าซ้ำ (0–1) |
| `IMAGE_DETAIL_LEVEL` | `standard` | `rich` = เพิ่มมิติภาพ |
| `CF_IMAGE_MODEL` | `@cf/black-forest-labs/flux-2-klein-4b` | โมเดลภาพ |
| `IMAGE_MAX_ATTEMPTS` / `IMAGE_RATE_LIMIT_RETRIES` / `IMAGE_RATE_LIMIT_WAIT` | `5` / `4` / `60` | retry ภาพและรอเมื่อเจอ 429 |
| `CHARACTERS_ENABLED` / `CHAR_REF_MAX_SIDE` / `CHAR_REF_BG` | `1` / `511` / `cream` | ตัวละครและภาพอ้างอิง (ต้อง < 512 px) |
| `SUBTITLES_ENABLED` / `SUBTITLE_KEYWORDS_ENABLED` | `1` / `1` | ซับเบิร์น / คำสำคัญสีเหลือง |
| `SUBTITLE_FONT` / `_FONT_SIZE` / `_MAX_CHARS` / `_MARGIN_BOTTOM` | `Loma` / `124` / `17` / `345` | รูปแบบซับ (อื่นๆ ดูหัวไฟล์ `subtitles.py`) |

## 3. วิธีทดสอบและใช้งาน

1. **Actions → daily-video → Run workflow** (ติ๊ก `test_mode`): เขียนบท + เสียง 2 ฉาก + ภาพ 2 ฉาก + เรนเดอร์ `test_output.mp4` ไม่บันทึกหัวข้อ ดาวน์โหลด Artifact `debug-or-test-…` มาฟัง/ดู
   - ใน log ขั้น 2 ตรวจว่าเสียงเป็น `gemini` จริง (ถ้าเป็น `edge` แปลว่า Gemini TTS ล้มแล้วสลับเงียบๆ)
   - เปิด `output/images/prompt_NN.txt` ตรวจว่าคำสั่งตัวละคร/identity/สไตล์อยู่ครบ
2. พอใจแล้วรันอีกครั้งโดยเอาเครื่องหมายถูกออก ได้ Artifact `daily-video-…` (`output.mp4`, `subtitles.srt`, `post_info.txt`, `script.json`) หลังจากนั้นรันเองทุกวัน 08:00 น. (เวลาไทย อาจล่าช้า 5–30 นาที)
3. ทดสอบออฟไลน์ (ไม่เรียก API): `python -m unittest discover -s tests -v`

**ต้องดูคลิปเองทุกครั้งก่อนโพสต์** — ไม่มี QC ภาพ/ข้อเท็จจริงอัตโนมัติ; `source_hint` เป็นแค่แนวทางแหล่งตรวจ ไม่ใช่การยืนยัน

## 4. หลักการสำคัญของบทและภาพ

- **Prompt เขียนบท:** ใช้สัดส่วนหัวข้อ 50/30/15/5 ในรอบ 20 วัน (สารคดี/ความรู้, Mystery & Storytelling, Viral Entertainment, ความบันเทิงเบาสมอง); เลือกโครงเรื่องให้เหมาะกับหัวข้อ ไม่บังคับ Big Reveal; เชื่อมฉากเป็นเรื่องเดียว อธิบาย What/Why/How/So what ตามหลักฐาน และใช้ภาษาไทยธรรมชาติ; HOOK ≤ 80 ตัวอักษร ไม่ทักทายและไม่บังคับรูปแบบ; แยกข้อเท็จจริง/ผลเบื้องต้น/สมมติฐาน; ห้ามแต่งตัวเลขและแหล่งอ้างอิง
- **สัดส่วนเนื้อหา** รอบ 20 วัน: 50% สารคดีและความรู้, 30% Mystery & Storytelling, 15% Viral Entertainment, 5% ความบันเทิงและอารมณ์ขัน (เป็นสัดส่วนการเลือกประเภทหัวข้อ ไม่ใช่ระดับความสนุกของแต่ละคลิป)
- **จำนวนฉาก** 8–12 เป็นเป้าหมายทั่วไป ไม่ถูกบังคับ
- **ภาพ:** สีน้ำพาสเทล รูปร่างจริง; มี `camera_angle`, `color_mood`, `visual_continuity`, `character_action` ต่อฉาก; สิ่งเดิมที่ปรากฏซ้ำใช้ `IDENTITY LOCK`
- **ตัวละคร OZONE/ORBI:** เลือกใช้ตามเนื้อหา รูปลักษณ์มาจากภาพอ้างอิง ฉาก 1 (ถ้ามี) = `hero_center`, ฉากอื่น = `bottom_left`, ห้ามมุมขวาล่าง; ปิดทั้งระบบด้วย `CHARACTERS_ENABLED=0`
- **เสียง:** Orus ตีความอารมณ์ตามความหมายของบทและบริบทฉากก่อน/หลัง ไม่แสดงเกินจริง; ปรับความดัง 2-pass -14 LUFS / -1 dBTP + limiter
- **ซับ:** บรรทัดเดียว คำสำคัญสีเหลือง เวลาแบ่งตามสัดส่วนตัวอักษรแล้วขยับชิดช่วงเงียบจริง; ถ้าซับฉากใดล้ม ระบบเรนเดอร์ใหม่ทั้งคลิปโดยไม่มีซับ

## 5. แก้ปัญหาจาก Log

| อาการ | สาเหตุ / วิธีแก้ |
|---|---|
| `[gemini:...] ใช้ไม่ได้ -> HTTP 404` | ชื่อรุ่นถูกเปลี่ยน/ปิด ระบบข้ามไปตัวสำรองเอง แต่ควรแก้ `GEMINI_MODEL` |
| `ทุกรุ่น Gemini TTS ล้มเหลว -> edge-tts` | โควตา/รุ่นปิด/รูปแบบคำขอไม่ตรง คลิปยังสำเร็จด้วยเสียงสำรอง ตรวจ log ว่าเกิดทุกวันหรือไม่ |
| `[cloudflare] HTTP 429` | ระบบรอแล้วลองใหม่ ถ้ายังไม่ผ่านการรันล้ม (ไม่มีโมเดลสำรอง) รันใหม่หลัง 00:00 UTC |
| `Cloudflare ปฏิเสธ HTTP 401/403/404` | ตรวจ Secrets `CLOUDFLARE_*` และ `CF_IMAGE_MODEL`; ถ้าเป็น 400/422 กับภาพอ้างอิง ลด `CHAR_REF_MAX_SIDE` หรือปิดตัวละคร |
| `has_living เป็น false แต่ image_prompt มีคำเกี่ยวกับหน้าตา` | ระบบให้ AI เขียนใหม่เอง ไม่ต้องทำอะไร |
| `หัวข้อ ... ซ้ำหรือใกล้เคียง ...` (ใน log ขั้น 1) | ปกติ ระบบให้ AI เลือกหัวข้อใหม่; ถ้าซ้ำเข้ามาจริง cache ประวัติอาจหาย ให้เพิ่มหัวข้อเดิมลง `output/topics_history.txt` ด้วยตนเอง |
| รันตามเวลาหยุดเอง | GitHub ปิด schedule ของ repo สาธารณะที่ไม่มี activity 60 วัน ใช้ repo private หรือกด Enable workflow ใหม่ก่อนครบ ~55 วัน |

## 6. ข้อจำกัดที่รู้อยู่

- ยังไม่ได้ทดสอบกับ API จริงหลังปรับ prompt v6.1 ให้รัน `test_mode` ก่อน
- ภาพจาก klein (4 สเต็ป) อาจเพี้ยนในรายละเอียด/ตัวละครเมื่อเป็นภาพกว้าง และไม่มี QC ภาพ
- Cache ประวัติหัวข้อใน Actions หมดอายุได้หากไม่มีการใช้ 7 วัน
- เอกสารรุ่นเก่า (v3.8–v5.x) อยู่ใน `docs/` และ `CHANGELOG.md`
