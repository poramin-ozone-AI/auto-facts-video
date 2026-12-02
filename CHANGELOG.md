# AUTO_FACTS_VIDEO v7.3 — Dynamic Character Behavior\n\n- Expanded script direction so OZONE/ORBI receive scene-specific full-body actions, facial expressions and environmental interactions.\n- Added temperature/weather/force reaction guidance (cold, heat, wind, rain, impact, danger, discovery), gated by narration evidence to avoid invented conditions.\n- Required distinct ORBI movement (hover height, tilt, rotation, direction) and screen expression instead of generic hovering.\n- Added consecutive-scene action variation guidance and strengthened image prompt rendering of readable poses and physical cues.\n- Preserved character references/identity, scene placement, image provider/model, TTS, subtitles, rendering and existing JSON compatibility.\n\n# Changelog

## v7.2 — Voice accuracy QC and audio-anchored subtitle timing

- Added Thai speech transcription using faster-whisper multilingual (`language=th`) and per-scene comparison against narration using CER plus ASR confidence.
- Added scene-local voice retry (up to two retries) with the active provider/voice; if Gemini voice QC still fails, the complete clip is regenerated with Edge TTS to avoid mixed voices.
- Edge TTS voice-QC failure stops the workflow and preserves diagnostics instead of silently publishing.
- Added per-scene Voice QC JSON and a summary; resume now requires matching PASS reports before skipping completed voice work.
- Added Whisper-segment-anchored subtitle timing. This interpolates original script cues within ASR-detected speech segments; it is explicitly not phoneme/word-level forced alignment.
- Subtitle rendering prefers validated alignment JSON and automatically falls back to the v7.1 proportional timing plus silence-snap behavior when alignment is missing or invalid.
- Added Voice QC / Alignment checks to final QC and persisted their artifacts in the resume cache.
- Kept existing TTS providers, image generation, subtitle styling, render settings and output format.


## v7.1 — Scene pacing, creative freedom, focused character references

- Removed all image-generation prompt instructions that direct whether lettering, text, symbols or formulas should appear. Subtitle rendering remains unchanged.
- Tightened script scene pacing guidance toward 2–4 seconds of narration per scene, with long visual beats split at natural content changes.
- Switched runtime character references from multi-pose master sheets to focused OZONE/ORBI images to reduce reference-sheet layouts being copied into generated scenes.
- Clarified that character references define identity only and each selected character should appear once as an integrated scene subject.
- Added technical image QC for valid 9:16 scene files, byte-identical duplicate images, and scene durations over five seconds; semantic visual review remains manual.
- Updated the visual QC checklist to judge all visible elements by relevance and factual fit, rather than banning text categorically.

# v7.0.1 — Character Master Sheets

- Use the supplied OZONE and ORBI master sheets as runtime image references.
- Preserve the existing character reference API and scene-selection behavior.
- Retain the focused PNG references as source assets; no new QC or pipeline stage was added.

# v7.0 (2026-12-02) — Prompt & JSON Optimization

- ปรับ Script Prompt ให้กระชับ แบ่งคำสั่งเป็นเนื้อหา การเล่าเรื่อง บทพากย์ และการออกแบบภาพ
- ลดคำสั่งปฏิเสธและข้อความซ้ำ เปลี่ยนเป็นคำสั่งเชิงบวกที่ระบุผลลัพธ์ชัดเจน โดยคงข้อกำหนดสำคัญด้านความถูกต้องและรูปแบบ JSON
- ปรับ Image Prompt Rules ให้จัดลำดับ Subject, Action, Setting, Visual Intent, Composition, Camera และ Lighting
- ย่อ Character Prompt สำหรับ OZONE/ORBI โดยคงการอ้างอิงภาพ รูปลักษณ์ ตำแหน่ง และการเป็นตัวประกอบ
- คง JSON field ที่สคริปต์ขั้นถัดไปใช้งานและคงพฤติกรรม Pipeline เดิม
- ไม่เพิ่ม Validator, Fact Checker, Vision AI, QC หรือขั้นตอนการผลิตใหม่
- ทำความสะอาดแพ็กเกจ: ตัด `__pycache__`, `.pyc`, `output/.gitkeep` และ `assets/characters/reference_sheets/` ซึ่งไม่ได้ถูกส่งให้โมเดลภาพออกจากชุดไฟล์สำหรับ commit; คง `ozone.png` และ `robot.png` ที่ runtime ใช้งาน

# v6.9 (2026-12-02) — Cinematic 3D Character Identity Lock

- เปลี่ยนสไตล์ภาพหลักจาก dimensional watercolor เป็น Premium Cinematic 3D Documentary; เน้นวัสดุสมจริง แสงภาพยนตร์ global illumination และ atmospheric depth
- เปลี่ยนภาพอ้างอิงตัวละครเป็นดีไซน์ 3D ใหม่ตามภาพ Character Reference ที่ผู้ใช้เลือก: OZONE และ ORBI แยกภาพกัน
- เก็บ Character Sheet ต้นฉบับไว้ใน `assets/characters/reference_sheets/` และใช้ภาพ crop เฉพาะตัวละครเป็นภาพอ้างอิงที่ส่งเข้า Cloudflare
- ปรับคำอธิบายและ Character Identity Lock ให้รักษาใบหน้า/ทรงผม/สัดส่วน/ชุด/รูปทรงหุ่นยนต์/วัสดุ/สี/รายละเอียดประจำตัว; อนุญาตให้เปลี่ยนท่าทางและสีหน้าตามฉาก
- คงการเลือกตัวละครรายฉาก, Visual Intent, prompt scene facts, Cloudflare FLUX.2 klein 4B, API/provider, TTS, subtitle, render, resume และ workflow เดิม
- ยังไม่ได้เรียก Cloudflare API จริง; ต้องทดสอบภาพจริงและตรวจด้วยสายตาเพื่อยืนยันความสม่ำเสมอของตัวละคร

# v6.8.2 (2026-12-02) — Character Look & Action Prompt Fixes

- ORBI: เปลี่ยน `desc` เป็นคำบอกลักษณะเชิงบวก (ลูกกลมเดียว ลำตัวคือหัว ลอยกลางอากาศ) และเพิ่ม `ORBI_HERO` ให้ฉาก 1 (`hero_center`) ลอยเหมือนฉากอื่น เดิมฉาก 1 ไม่มีประโยคลอยเลย ORBI จึงถูกวาดเป็นตัวยืนมีแขนขา
- ภาพอ้างอิงบอกเฉพาะรูปลักษณ์ (ดีไซน์ สี ชุด) ท่าทางและสีหน้าให้วาดใหม่ตาม `character_action` ของฉาก
- ตัดคำสั่ง "stands... looking toward the main subject" ที่บังคับท่ายืนเหมือนกันทุกฉาก (`OZONE_BOTTOM_LEFT`) เหลือเฉพาะตำแหน่ง/ขนาด; `hero_center` แยกคำสั่งตามตัวละคร (`OZONE_HERO`, `ORBI_HERO`)
- `character_action` เป็นคำสั่ง mandatory ที่บอกว่าท่าทางต้องตามนี้ และมีคำสั่งสำรอง (ทำกิจกรรมกับวัตถุหลัก) เมื่อ AI ไม่ได้ให้ค่ามา
- Prompt เขียนบท: `character_action` ต้องเป็นประโยคกริยาที่เห็นภาพ ระบุส่วนร่างกายและสิ่งที่ทำกับวัตถุ ท่าไม่ซ้ำฉากก่อน; `visual_continuity` ฉากติดกันที่เป็นวัตถุเดียวกันต้องต่างมุม/ส่วน/ระยะ; `image_prompt` ให้วัตถุหลักเต็มความสูงภาพ
- `SAFE_AREA_GUIDANCE`: เพิ่ม "filling most of the frame height"
- ไม่แตะการเรนเดอร์ (ภาพนิ่งตามเดิม) ไม่เปลี่ยน API/provider/model; ยังไม่ได้ทดสอบกับ Cloudflare API จริง ต้องรัน test mode และตรวจภาพด้วยสายตา

# v6.8.1 (2026-12-01) — Image Prompt Fixes

- ฟิลด์ `main_subject`, `visual_action`, `must_show`, `color_mood`, `visual_continuity`, `character_action` ต้องเป็นอังกฤษ: เปลี่ยน placeholder ใน JSON ตัวอย่างเป็นอังกฤษ เพิ่มกฎใน `1_generate_script.py` และ `build_prompt` ทิ้งค่าที่มีอักษรไทยพร้อม WARNING
- ตัด `must_show_text` ทั้งระบบ (ไม่ส่งเข้า prompt ภาพ, ไม่อยู่ใน JSON ตัวอย่าง, `prepare_script` ลบทิ้ง) เพราะ `4_render_video.py` ไม่มีฟีเจอร์ใส่ข้อความ; รวมกฎข้อความให้ตรงกัน: ภาพสะอาด ยกเว้นสัญลักษณ์/สูตรวิทยาศาสตร์ที่ฉากต้องใช้ เช่น O₂
- รวมคำสั่งมิติ/แสงเงา (เดิมซ้ำ 4 ที่) เป็นบล็อกสไตล์เดียว ย่อ `character_instruction` และย้าย `character_action` เป็น mandatory; prompt ตัวอย่างฉาก 1 จาก 3,324 เหลือราว 2,340 ตัวอักษร (งบ 2,400) ทำให้ color_mood/continuity ยังเข้า prompt
- เขียน prompt ภาพเป็นเชิงบวกทั้งหมด (ตัด no/never/without/not เช่น "no flat icon", "Never flatten", "No decorative typography")
- ฉาก 1 (`hero_center`): ตัวละครเป็นตัวประกอบ เล็กกว่าวัตถุหลัก ไม่ใช่ "ตัวใหญ่กลางภาพ" แก้ให้ตรงกันทั้ง `style.py` และ `1_generate_script.py`
- ไม่เปลี่ยน API/provider/model, TTS, subtitle, render, workflow หรือ resume; ยังไม่ได้ทดสอบกับ Cloudflare API จริง ต้องรัน test mode และตรวจภาพด้วยสายตา

# v6.8 (2026-12-01) — Depth & Volume Rendering Upgrade

- ปรับสไตล์ภาพเป็น **dimensional watercolor**: สีน้ำเป็นสื่อการลงสี ไม่ใช่การบังคับให้วัตถุเป็นภาพแบน
- เพิ่มคำสั่งบังคับด้านปริมาตรวัตถุ ความหนา ระนาบด้านหน้า/ด้านข้าง และความสัมพันธ์ของชิ้นส่วน
- เพิ่มคำสั่งแสงทิศทางเดียว เงาบนรูปทรง เงาตกกระทบ และ ambient occlusion เพื่อเพิ่มมิติ
- ยกระดับกล้องที่เลือกตามฉากให้เป็นคำสั่งหลัก ไม่ใช่คำแนะนำเสริมที่อาจถูกตัดเมื่อ Prompt ยาว
- เปลี่ยนค่าเริ่มต้น `IMAGE_DETAIL_LEVEL` จาก `standard` เป็น `rich` ทั้งในโค้ดและ GitHub Actions; `standard` ยังคงมีมิติพื้นฐาน
- คง Cloudflare FLUX.2 klein 4B, provider, API, ตัวละคร, ขนาดภาพ, TTS, subtitle, render และ resume เดิม
- ไม่เพิ่ม Vision AI หรือ API ที่มีค่าใช้จ่าย; Visual QC ยังคงต้องตรวจด้วยสายตา
- เพิ่มเกณฑ์ QC สำหรับความลึก มุมมอง แสงเงา และรูปทรงวัตถุ
- ยังไม่ได้ยืนยันผลจาก Cloudflare API จริง; ต้องรัน test mode และเปรียบเทียบภาพก่อน/หลัง

# v6.7 (2026-12-01) — Visual Storytelling & Image Relevance

- เพิ่ม Scene Visual Intent ต่อฉาก: `visual_intent`, `main_subject`, `visual_action`, `must_show`, `must_show_text`; บทเก่ายังทำงานได้โดยอนุมาน intent จาก narration/image_prompt
- เพิ่มรูปแบบภาพ 6 แบบ: Object Focus, Scientific Illustration, Cross Section, Process Visualization, Scale Comparison, Environmental Context
- ปรับ Prompt ภาพให้ยึดวัตถุ/เหตุการณ์ที่ narration กล่าวโดยตรง มีจุดสนใจหลักเดียว อ่านออกบนหน้าจอมือถือ ลดองค์ประกอบตกแต่งและภาพเชิงบรรยากาศที่ไม่ช่วยอธิบาย
- เพิ่ม Relevant Text Only: ห้ามอักษรสุ่ม/ข้อความตกแต่ง/ป้ายปลอม/โลโก้/ลายน้ำ; อนุญาตสูตร สัญลักษณ์ หน่วย หรือป้ายสั้นที่เกี่ยวข้องและระบุไว้เท่านั้น; แนะนำเรนเดอร์ข้อความภายหลัง
- ปรับ OZONE/ORBI ให้เป็นตัวประกอบ ไม่บังหรือแย่งจุดสนใจ และให้ใช้ `characters: []` เมื่อฉากต้องเน้นวัตถุ/โครงสร้าง/กระบวนการ
- ปรับ `style.py` ให้ประกอบ Visual Intent และข้อมูลวัตถุ/การกระทำ/องค์ประกอบ/ข้อความที่จำเป็นเข้า Prompt โดยไม่ตัด Scene facts และ IDENTITY LOCK
- อัปเดต README และเอกสารข้อจำกัด QC
- ไม่เปลี่ยน API/provider/model, TTS, subtitle, render, image dimensions, workflow, resume หรือ technical QC; ไม่มีการเพิ่ม Vision AI semantic QC หรือค่าใช้จ่าย API

# v6.6.1 (2026-11-30) — Release Body, History Order, Thai Topic Matching

- Release ใช้ `output/post_info.txt` เป็นเนื้อหา (ชื่อคลิป + คำอธิบาย + แฮชแท็ก) แทนข้อความคงที่; ไม่มีผลกับไฟล์ `output.mp4`
- ย้ายขั้น "5) Save topic history" และ "Persist topic history cache" ให้ทำก่อนขั้น Release (หลัง QC ผ่าน) กันได้หัวข้อซ้ำถ้าขั้นหลัง Release ล้มแล้วรอบถัดไป resume บทเดิม
- `normalize_topic` ใน `1_generate_script.py` เก็บอักขระกลุ่ม Mark (สระ/วรรณยุกต์ไทย) ไว้ เดิมถูกตัดทิ้งด้วย `[^\w]`; กฎ "ข้อความย่อย" เพิ่มความยาวขั้นต่ำจาก 8 เป็น 12 ตัว (`SUBSTRING_MIN_CHARS`); ค่าความคล้าย 0.75 ไม่เปลี่ยน
- แก้คอมเมนต์ใน `wip.py` ที่ยังอ้าง Artifact; README ปรับเวอร์ชัน เพิ่มวิธีวางไฟล์ที่ราก repo และแก้ข้อความอ้างถึง `tests/` ที่ไม่ได้แนบมา
- ไม่เปลี่ยน Prompt, เสียง, ภาพ, ซับ, การเรนเดอร์, Resume หรือ Technical QC

# v6.6 (2026-11-30) — Direct MP4 Release Download

- เปลี่ยนการส่งออกคลิปเต็มจาก Actions Artifact เป็น GitHub Release Asset โดยแนบเฉพาะ `output/output.mp4` ให้ดาวน์โหลดเป็น MP4 โดยตรง ไม่ต้องแตก ZIP
- สร้าง Release ใหม่ทุกรอบที่ผลิตคลิปเต็มสำเร็จ ใช้ Tag จาก `run_id` และ `run_attempt` เพื่อไม่ชนกันเมื่อ rerun และเก็บคลิปย้อนหลังแยกตามรอบ
- เพิ่ม Workflow permission `contents: write` เฉพาะเพื่อสร้าง Release และอัปโหลดไฟล์
- คง Debug/Test Artifact อายุ 7 วันสำหรับรอบทดสอบและรอบล้มเหลว; Test Mode ไม่สร้าง Release
- ไม่เปลี่ยนสคริปต์สร้างบท/เสียง/ภาพ, Subtitle, Render, Quality Check, topic history, Resume หรือ Actions cache

# v6.5.1 (2026-11-30) — Per-Scene Voice Resume

- ปรับ `scripts/2_generate_voice.py` ให้ Resume เสียงเป็นรายฉากผ่าน `output/audio/.voice_resume.json`
- เมื่อ Workflow ล้มแล้วเริ่มใหม่ ระบบตรวจไฟล์เสียง, ffprobe duration, hash ของ narration และการตั้งค่าเสียง ก่อนข้ามฉากที่สร้างสำเร็จแล้ว; สร้างเฉพาะฉากที่ขาดหรือไม่ตรงกับบท/การตั้งค่าปัจจุบัน
- บันทึก manifest แบบ atomic หลังแต่ละฉากสำเร็จ เพื่อให้รอบถัดไปทำต่อได้แม้ล้มกลางคลิป
- ล็อก TTS provider/model ให้เหมือนกันทั้งคลิป; หาก Gemini ล้มเหลวและต้อง fallback จะล้างเสียง Gemini แล้วสร้าง Edge TTS ใหม่ทั้งคลิป เพื่อไม่ให้เสียงต่างผู้ให้บริการปะปน
- Fingerprint ของ Gemini รวม narration ฉากปัจจุบันและบริบทฉากก่อนหน้า/ถัดไป เพื่อไม่ใช้เสียงเก่าที่สร้างจากบริบทคนละชุด
- ไม่เปลี่ยน Prompt, เสียง Orus, Edge voice, การตัดต่อ, Subtitle, ภาพ หรือขั้นตอน QC; โหมด `--test` และการทำงานแบบ fresh start ยังคงสร้างใหม่ตามปกติ
- เพิ่ม `tests/test_v651_voice_resume.py` 4 เคส; รวม Offline Tests **50 เคสผ่าน** โดยไม่เรียก API จริง

# v6.5 (2026-11-30) — Hook Refinement

- ลดเพดานความยาว HOOK จาก 80 เหลือ **60 ตัวอักษร** ทั้งค่าเริ่มต้นในสคริปต์และค่าใน GitHub Actions workflow
- ปรับ Prompt ให้ตั้งเป้า HOOK ที่พูดจบในราว 3–5 วินาที โดยเน้นหนึ่งประโยคที่คมชัดเมื่อเหมาะสม
- เพิ่มแนวทางเลือกแรงดึงดูดตามเนื้อหา (ความประหลาดใจ ปริศนา ความขัดแย้ง การค้นพบ ผลกระทบ หรือภาพชวนสงสัย) และสร้าง Curiosity Gap ที่มีคำตอบรองรับในคลิป
- กำหนดให้ภาพฉากแรกสัมพันธ์กับประเด็นใน HOOK และฉาก 2 รับช่วงทันทีโดยให้ข้อมูลใหม่
- คง Dynamic Hook ไม่บังคับคำขึ้นต้น/รูปแบบ และคงหลักความถูกต้อง ไม่ใช้ Clickbait
- เป็นการปรับ Prompt และค่าเริ่มต้นเท่านั้น: **ไม่มีการเพิ่ม Validator หรือขั้นตอน QC**; พฤติกรรมอื่นของ Pipeline ไม่เปลี่ยน

# v6.4 (2026-11-30) — Prompt-First Production & Duplicate Topic Retry

- ใช้ v6.3.3 เป็นฐาน; เน้น Prompt ที่ชัด กระชับ และให้ AI สร้างผลงานให้ตรงเป้าตั้งแต่ครั้งแรก ลดคำสั่งซ้ำ/รายละเอียดตกแต่งที่ไม่จำเป็น
- คงประวัติหัวข้อ 60 เรื่องล่าสุดใน Prompt และเพิ่มการตรวจหัวข้อซ้ำ/ใกล้เคียงหลัง AI ตอบกลับ: ตรงตัว, ข้อความย่อย (อย่างน้อย 8 ตัวอักษร), และความคล้ายเชิงข้อความด้วย `difflib` (ค่าเริ่มต้น 0.75)
- หากหัวข้อซ้ำ ให้ส่ง Feedback เฉพาะเรื่องหัวข้อเพื่อให้ AI เลือกเรื่องใหม่ภายในหมวดย่อยเดิม; ลองเปลี่ยนหัวข้อเพิ่มสูงสุด 2 ครั้งต่อ Workflow; หากยังซ้ำให้เตือนและใช้คำตอบล่าสุดผลิตต่อ ไม่ตรวจหรือส่งกลับแก้ Script ในด้านอื่น
- ยังคงไม่มี Validator ด้าน HOOK, ตัวละคร, Placement, IDENTITY LOCK, ใบหน้าวัตถุ หรือคุณภาพภาพ; ปัญหาเหล่านี้คุมด้วย Prompt และผู้ใช้ตรวจคลิปเองก่อนโพสต์
- คง `topics_history.txt` และการบันทึกหลังเรนเดอร์สำเร็จ, GitHub Actions cache, Resume, TTS, ภาพ, Subtitle, Render และ Technical QC เดิม
- เพิ่ม/ปรับ offline tests สำหรับ duplicate topic guard และยืนยันว่าไม่มี quality validators กลับมา (รวม 43 เคสผ่าน)

# v6.3.3 (2026-11-30) — Remove Script Validators, Prompt-Only Quality

**ผู้ใช้สั่ง: ตัดตัวตรวจบททั้งหมด เน้น prompt กระชับ ชัดเจน รัดกุมแทน (ผู้ใช้ตรวจคลิปเองก่อนโพสต์ และไม่ต้องการให้งานหยุด/เสียโทเคนซ้ำ)**
- ลบ `validate()` และตัวตรวจทั้งหมดในขั้น 1: หัวข้อซ้ำ (`similar_topic`, `SIMILAR_TOPIC_RATIO`), HOOK (`check_hook`), ตัวละคร (`check_scene_characters`), placement (`check_placements`), IDENTITY LOCK (`check_identities`), วัตถุมีหน้าตา (`check_scene_faces`) และระบบส่งข้อผิดพลาดกลับให้โมเดลแก้ (`with_feedback`)
- เพิ่ม `prepare_script()` ปรับข้อมูลให้ขั้นถัดไปใช้ได้โดยไม่ปฏิเสธบท: เติมค่าสำรอง `camera_angle`/`color_mood`/`has_living`, จัดรหัสตัวละครและ placement (ฉาก 1 = hero_center, ฉากอื่น = bottom_left), ตัด keywords ที่ไม่อยู่ใน narration, ข้ามฉากที่ไม่มี narration
- ยังล้มเฉพาะกรณีเรียก AI ไม่ได้ทุกตัว หรือคำตอบไม่ใช่ JSON/ไม่มีฉากพากย์ได้เลย (ไม่มีอะไรให้ผลิตต่อ)
- Prompt: ตัดบรรทัดซ้ำ (ฉาก 2 รับช่วง HOOK), ตัดเงื่อนไข "IDENTITY LOCK ≥ 25 ตัวอักษร" ที่มีไว้ให้ตัวตรวจ, เพิ่มบรรทัดสรุปกฎที่ต้องทำให้ถูกตั้งแต่ครั้งแรก (ระบบไม่ตรวจซ้ำ)
- ไม่แตะการตรวจทางเทคนิคขั้น 2–6 (ไฟล์เสียง/ภาพ/วิดีโอ/QC ไฟล์สุดท้าย) ซึ่งกันไฟล์เสียหาย ไม่ใช่การตรวจคุณภาพเนื้อหา
- เทสต์: ลบเทสต์ของตัวตรวจ (`check_hook`, `similar_topic`) เพิ่ม `tests/test_v633_no_validators.py` รวม 39 เคส; ผ่านทั้งหมดแบบออฟไลน์

# v6.3.2 (2026-11-30) — Resume After Failure & Housekeeping

**ระบบทำต่อจากรอบที่ล้ม (ผู้ใช้อนุมัติให้คงไว้และบันทึกในเอกสาร)**
- เพิ่ม `scripts/wip.py` (`decide` / `mark`): เก็บบท เสียง ภาพ และสถานะ (`output/wip/`) ใน GitHub Actions cache เมื่อรันล้ม; รอบถัดไปดึงกลับมาทำต่อ ข้ามงานที่เสร็จแล้ว (ตั้ง `RESUME_FROM_WIP=1` ให้ขั้น 1–3)
- เงื่อนไขทำต่อ: รอบก่อนล้ม, `script.json` ใช้ได้, ไม่เก่าเกิน `RESUME_MAX_HOURS` (36), ทำต่อไม่เกิน `RESUME_MAX_ATTEMPTS` (3) ครั้ง, ไม่มีธง `output/wip/discard` (ขั้น 2 ตั้งเมื่อความยาวเสียงนอกขอบเขต)
- workflow เพิ่มขั้น "Restore unfinished work", "Decide resume or fresh start", "Mark resume state", "Save unfinished work to cache"; โหมดทดสอบไม่ใช้ระบบนี้
- เพิ่ม `tests/test_v632_wip.py` 17 เคส (เก่าเกิน 36 ชม., ครบ 3 ครั้ง, ธง discard, สถานะ done, script ใช้ไม่ได้, ไม่ลบ `topics_history.txt`, รอบ fail→resume ซ้ำ ฯลฯ) รวมทั้งหมด 39 เคส ไม่เรียก API จริง

**แก้เอกสาร/workflow**
- README: เพิ่มแถว `wip.py` ในตาราง Pipeline, ตัวแปร `RESUME_*` และหัวข้อ "ทำต่อจากรอบที่ล้ม", แก้ข้อจำกัดที่ล้าสมัย (v6.1 → v6.3.x), แก้ข้อความอ้างถึง `docs/` ที่ไม่มีใน repo, ตัดสัดส่วน 50/30/15/5 ที่ซ้ำกันสองจุด
- workflow: Artifact `debug-or-test-…` อัปโหลด `output/images/prompt_*.txt` ด้วย (README สั่งให้เปิดไฟล์นี้)
- ลงทะเบียนตัวแปรที่เดิมมีเฉพาะในโค้ดไว้ใน workflow/README ด้วยค่าเดียวกับค่าเริ่มต้น (พฤติกรรมไม่เปลี่ยน): `GEMINI_MAX_OUTPUT_TOKENS`, `GROQ_MAX_TOKENS`, `IMAGE_PROMPT_MAX_CHARS`, `GEMINI_TTS_FALLBACK_MODELS`, `SUBTITLE_SILENCE_DB`, `SUBTITLE_OUTLINE`
- ลบฟังก์ชัน `todays_category()` ที่ไม่มีที่เรียกใช้ (ใช้ `todays_content_plan()` แทน)
- `requirements.txt` จำกัดเวอร์ชันหลัก (`<3`, `<8`, `<6`, `<13`) กันอัปเกรดข้ามรุ่นใหญ่
- ZIP ไม่รวม `ARCHIVE_*.md` อีกต่อไป (เป็นเอกสารอ้างอิงเก่า ไม่ได้อยู่ใน repo); อัปเดต `PROJECT_SPEC.md` ให้ตรง v6.3.2
- ไม่เปลี่ยนโมเดล/provider, prompt, ภาพ, เสียง, ซับ, การเรนเดอร์ หรือ QC

# v6.3 (2026-11-29) — Image Prompt & Aspect-Ratio Refinement

## v6.3.1 — Scene pacing prompt refinement (2026-11-29)

- ปรับ Prompt การแบ่งฉากให้ยึดจังหวะการเล่าและการเปลี่ยนข้อมูล แทนการแบ่งตามจำนวนประโยค
- เพิ่มหลักการรวมฉากเมื่อใช้ภาพเดียวกันได้ และแยกฉากเมื่อมีประเด็น/กลไก/ภาพใหม่ที่จำเป็น
- คง 8–12 ฉากเป็นแนวทางทั่วไป พร้อมช่วงจำนวนฉากตามความยาวคลิปแบบไม่บังคับ
- ระบุให้หลีกเลี่ยงภาพซ้ำ การเปลี่ยนภาพโดยไร้เหตุผล และภาพเดิมที่ค้างนานเกินความจำเป็น
- ไม่เพิ่ม QC, validation, API, ขั้นตอนการผลิต หรือการเรียกบริการเพิ่มเติม


**คุณภาพ Prompt ภาพ**
- จัดลำดับความสำคัญใหม่: คำอธิบายฉาก/ข้อเท็จจริง, IDENTITY LOCK, ตัวละคร และสไตล์เป็นข้อมูลหลัก; คำแนะนำมุมกล้อง/สี/ความต่อเนื่อง/ท่าทางเป็นส่วนเสริม
- ไม่ตัดคำอธิบายฉากหรือ IDENTITY LOCK เมื่อ Prompt ยาวเกินงบ; ตัดเฉพาะคำแนะนำเสริมที่ไม่จำเป็น และแจ้ง WARNING หากส่วนหลักยาวเกินเพดาน
- ใช้มุมกล้องตาม `camera_angle` ที่ AI เลือกเชิงความหมาย ไม่วนมุมตามเลขฉาก
- เพิ่มคำแนะนำเรื่ององค์ประกอบภาพ 9:16, safe area สำหรับซับ, แสง/เงา/มิติ และการลดสิ่งรบกวน โดยไม่บังคับรูปแบบภาพเดียวกันทุกฉาก

**การจัดสัดส่วนภาพ**
- แก้การยืดภาพผิดสัดส่วน: ภาพหลักใช้ contain โดยไม่บิดเบือน และเติมพื้นที่ที่เหลือด้วยภาพเดียวกันแบบ cover + blur ผสมโทนครีมอ่อน
- ขั้น render ใช้ scale แบบรักษาสัดส่วนและ pad เป็น safety fallback สำหรับภาพเก่าหรือภาพที่ไม่ตรง 9:16
- ภาพต้นทาง 9:16 ยังคงเต็มเฟรมตามเดิม; output ยังคง 720×1280 และวิดีโอ 1080×1920

**ขอบเขตและการทดสอบ**
- คง Cloudflare FLUX.2 klein 4B, API/provider, ตัวละคร, ภาพนิ่ง, ไม่มี zoom/motion และไม่มี Image QC ใหม่
- เพิ่ม offline tests 5 กรณี; รวมการทดสอบทั้งหมด 22 กรณีผ่าน โดยไม่เรียก Cloudflare API จริง

# v6.2 (2026-11-29) — Content Strategy & Natural Documentary Storytelling

**กลยุทธ์เนื้อหา**
- เพิ่มสัดส่วน 50/30/15/5 แบบรอบ 20 วัน: สารคดีและความรู้ 10 วัน, Mystery & Storytelling 6 วัน, Viral Entertainment 3 วัน, ความบันเทิง/อารมณ์ขัน 1 วัน
- เพิ่มการเลือกหมวดย่อยตามเสาหลักและวัน UTC แบบ deterministic; ไม่เพิ่ม API, provider, state ถาวร หรือขั้นตอนผลิต
- คงหมวดข้อเท็จจริงเดิม 8 หมวดไว้เป็นหมวดย่อยของเสาหลักสารคดีและความรู้

**คุณภาพบท**
- เพิ่มรูปแบบการเล่าเรื่องหลายแนว: Mystery, Discovery, Cause & Effect, Contrast, Documentary, Hidden Mechanism
- ยกเลิกการบังคับให้ทุกเรื่องต้องมี Big Reveal/จุดหักมุม; ใช้ insight หรือข้อเท็จจริงที่มีคุณค่าแทนเมื่อเหมาะสม
- เพิ่มการเชื่อมฉากกลางให้เป็นเรื่องเดียว และกรอบ What / Why / How / So what ตามหลักฐาน
- เพิ่มข้อกำหนด What If/Mystery ให้แยกสมมติฐานกับข้อเท็จจริง และบอกตรงๆ เมื่อยังไม่มีคำตอบ
- เพิ่มความระมัดระวังการอ้างอิง/การขยายผลการทดลอง และปรับภาษาพากย์ให้เป็นธรรมชาติ มีจังหวะพัก ไม่เร้าอารมณ์ซ้ำ
- คง JSON schema, Validator, providers, models, TTS, ภาพ, ตัวละคร, ซับ, render, QC และ workflow เดิม

**เอกสาร/ทดสอบ**
- อัปเดต README และ PROJECT_SPEC เป็น v6.2
- เพิ่ม offline tests สำหรับรอบสัดส่วน 20 วันและข้อกำหนด Content Prompt

# v6.1 (2026-11-29) — Compact Prompt & Cleanup

**Prompt (หลัก)**
- เขียน PROMPT เขียนบท, กฎภาพ (`image_rules`) และกฎตัวละคร (`character_prompt_parts`) ใหม่ให้สั้นกระชับ: จาก ~13,800 เหลือ ~8,400 ตัวอักษร (ภาษาไทยลด ~44%) โดยรวมกฎที่พูดซ้ำ (โครงเรื่อง/Escalation, "ทุกฉากต้องเพิ่มความเข้าใจ"/"ทุกประโยคต้องทำหน้าที่", กฎ has_living/รูปร่างจริง) และจัดเป็นหมวด: ความถูกต้อง → โครงเรื่อง → บทพากย์ → ภาพ → ตัวละคร → กฎ image_prompt
- คงข้อกำหนดที่ Validator พึ่งพาครบ: HOOK ≤ `HOOK_MAX_CHARS`/ไม่ทักทาย, รูปแบบ `IDENTITY LOCK: [..]` (≥ 25 ตัวอักษร ห้ามคำกว้าง), `has_living` + คำต้องห้ามหน้าตาในฉากไม่มีชีวิต, ชื่อ OZONE/ORBI ใน image_prompt, placement, ห้ามมุมขวาล่าง, keywords ต้องคัดลอกจาก narration, camera_angle 9 ค่า
- ไม่เปลี่ยน JSON schema, provider, โมเดล, ตัวแปร env หรือพฤติกรรมของ Validator; ไม่เพิ่มการซูม (ยังเป็นภาพนิ่งล้วน)
- Groq (ตัวสำรอง) มีโอกาสใช้ได้จริงมากขึ้นจากพรอมต์ที่สั้นลง แต่ยังไม่ได้ทดสอบกับ API จริง

**แก้บั๊ก/ความไม่สอดคล้อง**
- `style.py`: แก้ `re.sub(r"\\s+", ...)` (จับข้อความ `\s` แทนช่องว่าง) เป็น `r"\s+"` ทำให้ prompt ภาพยุบช่องว่างซ้อนได้ถูกต้อง
- ลบ `\n` หลงใน PROMPT (ทำให้มีบรรทัดว่างแทรก) และใน docstring ของ `3_generate_images.py`
- ลบตัวแปร `scene_min/scene_max` ที่ส่งเข้า `PROMPT.format` แต่ไม่ได้ใช้
- `.gitignore`: ตัดข้อยกเว้น `topics_history.txt` ที่ขัดกับการเก็บประวัติด้วย Actions cache; ไม่แนบ `__pycache__/*.pyc` ใน ZIP
- workflow: `timeout-minutes` 60 → 90 รองรับกรณี 429 ต่อเนื่องหลายฉาก

**ตามที่ผู้ใช้สั่งเพิ่ม (เป็นข้อยกเว้นของกฎล็อกขอบเขต)**
- กันหัวข้อซ้ำแบบใกล้เคียง: `similar_topic()` ตรวจตรงตัว / ข้อความสั้นอยู่ในข้อความยาว (≥ 8 ตัวอักษร) / ความคล้าย `difflib` ≥ `SIMILAR_TOPIC_RATIO` (0.75) ไม่ผ่านจะให้ AI เลือกหัวข้อใหม่ผ่านระบบ retry เดิม
- `6_quality_check.py`: เพิ่ม **คำเตือนเท่านั้น** (ไม่ทำให้ล้ม) เมื่อความยาว > 180 วินาที หรือความดังเสียงห่างจาก -14 LUFS เกิน 2 LU (ข้ามในโหมดทดสอบ)

**เอกสาร/ทดสอบ**
- README เขียนใหม่ให้สั้น; ประวัติ README เดิมและ CHANGELOG รุ่น v5.8 ลงไปย้ายไปโฟลเดอร์เอกสารนอก repo (ไม่ commit)
- เพิ่ม `tests/test_v61.py` (6 เคส, ออฟไลน์): ขนาดพรอมต์ ความครบของกฎที่ Validator พึ่งพา หัวข้อซ้ำใกล้เคียง และการยุบช่องว่างใน prompt ภาพ (รวมกับ test_v60_hook เป็น 12 เคส)

# v6.0 (2026-11-29) — Dynamic Hook & Discovery Storytelling

- ยกเลิกการบังคับให้ HOOK ขึ้นต้นด้วย “คุณรู้หรือไม่ว่า”; วลียังคงใช้ได้ตามความเหมาะสม แต่ไม่ใช่ข้อบังคับหรือคำต้องห้าม
- เพิ่ม Dynamic Hook ให้เลือกได้ทั้งประโยคบอกเล่า คำถาม ปริศนา ข้อเท็จจริง ความขัดแย้ง และการค้นพบ โดยไม่บังคับรูปแบบเดียว
- ปรับ HOOK ให้สั้น กระชับ เป้าหมาย 1–2 ประโยคหรือประมาณ 5–10 วินาที; จำกัดความยาวรวมเริ่มต้น 80 ตัวอักษรผ่าน `HOOK_MAX_CHARS`
- ปรับ `check_hook()` ให้ไม่ตรวจคำขึ้นต้นหรือรูปแบบคำถาม ตรวจเฉพาะการไม่ทักทายและความยาวรวม
- ยกระดับ Content Prompt เป็นแนวนักสำรวจค้นพบความลับ เพิ่ม Discovery, Surprise, Escalation, Big Reveal และ Payoff พร้อมให้ AI ทบทวนคุณภาพบทก่อนส่ง
- เพิ่มแนวทางรักษาความสนใจช่วงกลางคลิปและให้ฉาก 2 รับช่วง Hook ทันที โดยยังยึดความถูกต้องของหลักฐานและไม่ใช้ clickbait
- ไม่เปลี่ยน API, provider, โมเดล, TTS, ตัวละคร, ระบบภาพ, subtitle, render, QC ทางเทคนิค, GitHub Actions workflow หรือขั้นตอนผลิตเดิม นอกเหนือจากค่า HOOK_MAX_CHARS
- อัปเดต README และ PROJECT_SPEC เป็น v6.0; ประวัติ v5.9 และรุ่นก่อนหน้ายังคงอยู่ด้านล่าง

# v5.9 (2026-11-29) — Content Quality & Storytelling
- ปรับกติกา Content Prompt ให้แยกข้อเท็จจริงที่ยืนยันแล้ว ผลการศึกษาเบื้องต้น สมมติฐาน และประเด็นถกเถียง พร้อมระบุขอบเขตหลักฐานใน narration เมื่อจำเป็น
- เพิ่มการอธิบายเหตุและผลและคำศัพท์เฉพาะด้วยภาษาไทยเข้าใจง่าย โดยไม่ลดทอนความหมาย
- อนุญาตการเปรียบเทียบเพื่อช่วยให้เห็นภาพเมื่อมีข้อมูลรองรับเท่านั้น ห้ามสร้างตัวเลขหรืออัตราส่วนเปรียบเทียบเอง
- กำหนดให้ทุกฉากเพิ่มความเข้าใจ ลดการพูดซ้ำ และเพิ่มความหลากหลายของตอนจบ โดยต้องคลี่คลาย HOOK ก่อน
- เปลี่ยน 8–12 ฉากเป็นเป้าหมายทั่วไป ไม่ใช่ข้อบังคับ; ถอดการปฏิเสธบทจาก Validator เมื่อจำนวนฉากอยู่นอกช่วง
- ไม่เพิ่มบริการ API, ขั้นตอน QC, Fact Checker อัตโนมัติ หรือ workflow ใหม่; คง `source_hint` สำหรับผู้ใช้ตรวจสอบเอง
- อัปเดต README และ PROJECT_SPEC ให้ v5.9 เป็นข้อกำหนดปัจจุบัน และคงข้อมูลรุ่นเก่าไว้เป็นประวัติ

## 2026-12-01 — เปลี่ยนเสียง Gemini TTS เริ่มต้นเป็น Puck
- เปลี่ยนค่าเริ่มต้น `GEMINI_VOICE` ในสคริปต์และ GitHub Actions จาก Orus เป็น Puck
- ตัดคำสั่งที่บังคับรักษาอัตลักษณ์/โทนเสียง Orus ออกจาก TTS base style; คงคำสั่งภาษาไทยชัดเจนและอ่านบทตรงต้นฉบับ
- คงระบบตีความอารมณ์ตามเนื้อหา, voice fingerprint/cache, Resume, retry, fallback และการประมวลผลเสียงเดิม
- อัปเดต README ให้ตรงกับเสียงเริ่มต้นใหม่
- ยังไม่ได้เรียก Gemini API, Commit, Push หรือรัน GitHub Actions
