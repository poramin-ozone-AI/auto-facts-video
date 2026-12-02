"""ขั้น 2: สร้างเสียงพากย์ทีละฉาก + วัดความยาวจริง -> output/audio/*.mp3 และอัปเดต script.json

ลำดับการทำงานตามสเปกข้อ 6.2:
1. พยายามสร้างทั้งคลิปด้วย Gemini TTS ก่อน (เสียงหลักเริ่มต้น: Puck)
   - เว้นระยะระหว่างฉาก >= 31 วินาที เพื่อไม่ชนโควตาฟรี (~2 RPM)
   - แปลงเสียงจาก response (รองรับทั้ง PCM ดิบ 24kHz 16-bit mono และ audio container) เป็น MP3
2. หากฉากใดฉากหนึ่งล้มเหลวครบโควตา retry -> ล้างไฟล์เสียง Gemini แล้วสร้างใหม่ทั้งคลิปด้วย edge-tts
   เพื่อป้องกันเสียงคนละคนปนกันในคลิปเดียว
3. เมื่อ RESUME_FROM_WIP=1 จะตรวจ manifest และไฟล์เสียงรายฉาก แล้วสร้างเฉพาะฉากที่ยังขาด/ไม่ตรงกับบทและการตั้งค่า
   โดยล็อก provider/model เดิมตลอดคลิป; ถ้าต้อง fallback จาก Gemini จะสร้าง Edge ใหม่ทั้งคลิป
4. v7.2 ตรวจเสียงจริงด้วย faster-whisper รายฉาก; Retry เฉพาะฉากสูงสุด 2 ครั้ง
   ถ้า Gemini ยังไม่ผ่านจะ fallback เป็น Edge ทั้งคลิป; Edge ไม่ผ่าน = หยุด
5. เมื่อ Voice QC ผ่าน จะสร้าง ASR-segment-anchored subtitle timing; หาก Alignment ล้มเหลวจะใช้ Legacy Subtitle

ตัวแปร env ที่ปรับได้:
  - GEMINI_TTS_MODEL (ค่าเริ่มต้น: gemini-3.8-flash-tts รองรับภาษาไทย)
  - GEMINI_TTS_FALLBACK_MODELS (ค่าเริ่มต้น: ว่าง) ใช้เมื่อรุ่นหลักใช้ไม่ได้/โควตาเต็มตั้งแต่ฉากแรก
    (เลือกรุ่นที่ใช้ได้จากฉากแรก แล้วใช้รุ่นเดียวกันทั้งคลิปเพื่อให้เสียงเหมือนกันตลอด)
    หมายเหตุ: gemini-3.8-flash-lite-tts ไม่รองรับภาษาไทย จึงไม่ใส่เป็นรุ่นสำรอง ถ้า 3.8 ใช้ไม่ได้ระบบจะสลับไป edge-tts
    รุ่นเก่า gemini-3.1-flash-tts-preview และ gemini-2.5-flash-preview-tts ปิดแล้ว 17 พ.ย. 2026 (โค้ดไม่รองรับรูปแบบของรุ่น preview อีกต่อไป)
  - GEMINI_VOICE     (ค่าเริ่มต้น: Puck; สามารถเปลี่ยนเป็นเสียง Gemini TTS อื่นได้)
  - GEMINI_TTS_DELAY (ค่าเริ่มต้น: 31 วินาที)
  - EDGE_VOICE       (ค่าเริ่มต้น: th-TH-NiwatNeural)
  - VOICE_RATE       (ค่าเริ่มต้น: +0%  v3.7 ปรับจาก -8% ให้ใกล้จังหวะ Gemini ที่เร็วขึ้น ปรับได้หลังฟังจริง)
  - VOICE_PITCH      (ค่าเริ่มต้น: -2Hz)
  - AUDIO_TAIL_PAD   (ค่าเริ่มต้น: 0.2 วินาที เว้นความเงียบท้ายแต่ละฉาก)
โหมดทดสอบ: python scripts/2_generate_voice.py --test
  (สร้างเสียงแค่ 2 ฉาก: ฉากแรก + ฉากที่อารมณ์ต่างจากฉากแรกใกล้กลางคลิปที่สุด; ไม่ทับ script.json
   ไม่ตรวจช่วงความยาวรวม; ใช้ผู้ให้บริการ/fallback ตามปกติ ดูบรรทัดสรุปว่าเป็น gemini หรือ edge)
"""
import asyncio
import base64
import json
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import time
import edge_tts
import requests

import voice_qc
import speech_alignment

OUT = pathlib.Path("output")
AUD = OUT / "audio"
AUD.mkdir(parents=True, exist_ok=True)

GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
GEMINI_TTS_FALLBACKS = [
    m.strip()
    for m in os.getenv("GEMINI_TTS_FALLBACK_MODELS", "").split(",")
    if m.strip()
]
GEMINI_TTS_MODELS = [GEMINI_TTS_MODEL] + [m for m in GEMINI_TTS_FALLBACKS if m != GEMINI_TTS_MODEL]
USED_TTS_MODEL = None
GEMINI_VOICE = os.getenv("GEMINI_VOICE", "Puck")
GEMINI_TTS_DELAY = float(os.getenv("GEMINI_TTS_DELAY", "31"))

EDGE_VOICE = os.getenv("EDGE_VOICE", os.getenv("VOICE", "th-TH-NiwatNeural"))
RATE = os.getenv("VOICE_RATE", "+0%")
PITCH = os.getenv("VOICE_PITCH", "-2Hz")

TAIL_PAD = float(os.getenv("AUDIO_TAIL_PAD", "0.2"))  # วินาที: เว้นความเงียบท้ายเสียงแต่ละฉาก ให้จังหวะไม่รีบ

MIN_TOTAL_WARN, MAX_TOTAL_WARN = 35.0, 95.0
MIN_TOTAL_HARD, MAX_TOTAL_HARD = 15.0, 150.0
RESUME = os.getenv("RESUME_FROM_WIP") == "1"  # ทำต่อจากรอบที่ล้ม (ตั้งโดย scripts/wip.py)
VOICE_MANIFEST = AUD / ".voice_resume.json"


def voice_already_done(data: dict) -> bool:
    """เสียงครบแล้วจากรอบก่อน และ cache ต้องตรงกับผู้ให้บริการ/รุ่น/เสียง/บทปัจจุบัน"""
    try:
        total = float(data.get("total_duration") or 0)
        provider = data.get("voice_provider")
        if not provider or not (MIN_TOTAL_HARD <= total <= MAX_TOTAL_HARD):
            return False
        scenes = data.get("scenes") or []
        if not scenes:
            return False
        manifest = load_voice_manifest()
        if manifest.get("provider") != provider:
            return False
        model = manifest.get("model") if provider == "gemini" else None
        for idx, scene in enumerate(scenes):
            previous_text = scenes[idx - 1].get("narration", "") if idx > 0 else ""
            next_text = scenes[idx + 1].get("narration", "") if idx + 1 < len(scenes) else ""
            if not cached_scene(scene, provider, model, manifest, previous_text, next_text):
                return False
            qc_path = pathlib.Path("output/voice_qc") / f"scene_{int(scene['id']):02d}.json"
            if os.getenv("VOICE_QC_ENABLED", "1") == "1":
                try:
                    qc_data = json.loads(qc_path.read_text(encoding="utf-8"))
                    if qc_data.get("status") != "PASS":
                        return False
                except Exception:
                    return False
            if os.getenv("SUBTITLE_ALIGNMENT_ENABLED", "1") == "1":
                align_path = pathlib.Path("output/alignment") / f"scene_{int(scene['id']):02d}.json"
                if not align_path.is_file():
                    return False
        return True
    except Exception:
        return False


def probe_duration(path: pathlib.Path) -> float:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"ffprobe อ่านความยาวไม่ได้: {path.name} ({r.stderr.strip()})")
    return float(r.stdout.strip())


def pad_tail(path: pathlib.Path, seconds: float = None):
    """เติมความเงียบท้ายไฟล์เสียง (ทำก่อนวัดความยาว จึงรวมอยู่ใน duration ที่ใช้เรนเดอร์)"""
    seconds = TAIL_PAD if seconds is None else seconds
    if seconds <= 0:
        return
    tmp = path.with_suffix(".pad.mp3")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-af", f"apad=pad_dur={seconds}",
         "-ar", "44100", "-ac", "1", "-b:a", "128k", str(tmp)],
        check=True,
    )
    tmp.replace(path)


def clear_audio_dir():
    for f in AUD.glob("*"):
        if f.is_file():
            f.unlink()


def load_voice_manifest() -> dict:
    """อ่านสถานะเสียงรายฉาก; ไฟล์เสียหรือ schema เก่าถือว่าไม่มี cache ที่เชื่อถือได้"""
    try:
        data = json.loads(VOICE_MANIFEST.read_text(encoding="utf-8"))
        if data.get("version") == 1 and isinstance(data.get("scenes"), dict):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"version": 1, "provider": None, "model": None, "scenes": {}}


def save_voice_manifest(data: dict) -> None:
    """เขียน manifest แบบ atomic ป้องกันไฟล์สถานะค้างครึ่งทาง"""
    AUD.mkdir(parents=True, exist_ok=True)
    tmp = VOICE_MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(VOICE_MANIFEST)


def narration_fingerprint(text: str, previous_narration: str = "", next_narration: str = "") -> str:
    # Gemini style ใช้บริบทฉากก่อนหน้า/ถัดไปด้วย จึงต้องรวมใน fingerprint เพื่อกันเสียงเก่าจากบริบทคนละชุด
    source = "\n<PREVIOUS>\n".join([previous_narration.strip(), text.strip(), next_narration.strip()])
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def voice_cache_config(provider: str, model: str = None) -> str:
    """Fingerprint การตั้งค่าเสียง เพื่อไม่ใช้ไฟล์เก่าที่สร้างด้วย voice/config คนละชุด"""
    if provider == "gemini":
        config = {"provider": provider, "model": model, "voice": GEMINI_VOICE, "tail_pad": TAIL_PAD}
    else:
        config = {"provider": provider, "voice": EDGE_VOICE, "rate": RATE, "pitch": PITCH, "tail_pad": TAIL_PAD}
    raw = json.dumps(config, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cached_scene(
    s: dict, provider: str, model: str = None, manifest: dict = None,
    previous_narration: str = "", next_narration: str = "",
):
    """คืน (path, duration) เมื่อไฟล์ฉากเดิมตรงกับบท/ผู้ให้บริการ/การตั้งค่าและตรวจเสียงได้"""
    manifest = manifest if manifest is not None else load_voice_manifest()
    if manifest.get("provider") != provider:
        return None
    if provider == "gemini" and manifest.get("model") != model:
        return None
    entry = manifest.get("scenes", {}).get(str(s.get("id")))
    if not entry or entry.get("narration_sha256") != narration_fingerprint(
        s.get("narration", ""), previous_narration, next_narration
    ):
        return None
    if entry.get("config_sha256") != voice_cache_config(provider, model):
        return None
    path = AUD / f"scene_{s['id']:02d}.mp3"
    try:
        if not path.is_file() or path.stat().st_size <= 1000:
            return None
        duration = round(probe_duration(path), 2)
        if duration <= 0.3 or abs(duration - float(entry.get("duration", 0))) > 0.15:
            return None
        return path, duration
    except Exception:
        return None


def record_cached_scene(
    s: dict, path: pathlib.Path, duration: float, provider: str, model: str = None,
    previous_narration: str = "", next_narration: str = "",
):
    manifest = load_voice_manifest()
    if manifest.get("provider") != provider or (provider == "gemini" and manifest.get("model") != model):
        manifest = {"version": 1, "provider": provider, "model": model, "scenes": {}}
    manifest["provider"] = provider
    manifest["model"] = model
    manifest.setdefault("scenes", {})[str(s["id"])] = {
        "narration_sha256": narration_fingerprint(
            s.get("narration", ""), previous_narration, next_narration
        ),
        "config_sha256": voice_cache_config(provider, model),
        "duration": round(float(duration), 2),
    }
    save_voice_manifest(manifest)


def parse_sample_rate(mime_type: str) -> int:
    m = re.search(r"rate=(\d+)", mime_type or "")
    return int(m.group(1)) if m else 24000


def convert_gemini_audio_to_mp3(raw_bytes: bytes, mime_type: str, out_mp3: pathlib.Path):
    """แปลง audio bytes จาก Gemini inlineData เป็น MP3 มาตรฐาน 44.1kHz mono"""
    mime = (mime_type or "").lower()
    tmp_in = out_mp3.with_suffix(".raw_in")
    tmp_in.write_bytes(raw_bytes)
    try:
        if "pcm" in mime or "l16" in mime or mime == "":
            rate = parse_sample_rate(mime)
            cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "s16le",
                "-ar",
                str(rate),
                "-ac",
                "1",
                "-i",
                str(tmp_in),
                "-ar",
                "44100",
                "-ac",
                "1",
                "-b:a",
                "128k",
                str(out_mp3),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(tmp_in),
                "-ar",
                "44100",
                "-ac",
                "1",
                "-b:a",
                "128k",
                str(out_mp3),
            ]
        subprocess.run(cmd, check=True)
    finally:
        if tmp_in.exists():
            tmp_in.unlink()


class ModelUnavailable(Exception):
    """รุ่นนี้ใช้ไม่ได้ (ไม่มีสิทธิ์/ไม่พบรุ่น) ลองซ้ำไม่ช่วย"""


TTS_BASE_STYLE_EN = (
    "Speak natural Thai with clear articulation and conversational phrasing. "
    "Speak the narration verbatim; never add, omit, paraphrase, or reorder words. "
    "Use natural pauses and intonation to clarify meaning."
)


def build_tts_style(
    narration: str = "",
    previous_narration: str = "",
    next_narration: str = "",
) -> str:
    """ให้ TTS ตีความความหมายจริงและกำหนดวิธีเล่า โดยรักษาความต่อเนื่องข้ามฉาก"""
    context = []
    if previous_narration.strip():
        context.append(f"Immediately preceding narration (context only, do not speak it): {previous_narration.strip()}")
    if next_narration.strip():
        context.append(f"Immediately following narration (context only, do not speak it): {next_narration.strip()}")
    context_text = " ".join(context)
    return (
        f"{TTS_BASE_STYLE_EN} "
        "Interpret the current Thai narration from its actual meaning, not from scene number or scene title. "
        "Independently determine the most truthful and natural emotional color and delivery. "
        "There is no fixed emotion list: the meaning may call for curiosity, restrained surprise, tension, "
        "seriousness, sadness, calm explanation, conviction, a subtle mixture, or neutral delivery; "
        "use none of these unless supported by the words. Do not announce or name an emotion. "
        "Choose appropriate vocal weight (light, neutral or firm), natural pacing, meaningful pauses, "
        "and selective emphasis on only the genuinely important words. Let one emotional direction continue "
        "across connected thoughts; change it only when the meaning genuinely changes. "
        "A surprising fact should sound quietly revealing rather than excited or shouted. "
        "Serious or painful material deserves respectful restraint. Keep uncertainty explicit: "
        "a possibility, estimate, allegation or hypothesis must never sound like a confirmed fact. "
        f"{context_text}"
    )


def build_tts_payload(
    model: str,
    narration: str,
    previous_narration: str = "",
    next_narration: str = "",
) -> dict:
    """ส่ง narration ตรงตัว; ใช้ speech_metadata.style กำกับการตีความและความต่อเนื่อง"""
    text = narration.strip()
    style = build_tts_style(text, previous_narration, next_narration)
    return {
        "contents": [
            {"role": "user", "parts": [{"text": text, "speech_metadata": {"style": style}}]}
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"voice": GEMINI_VOICE}},
        },
    }


def call_gemini_tts_scene(
    narration: str, out_mp3: pathlib.Path, model: str,
    previous_narration: str = "", next_narration: str = "",
):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ไม่มี GEMINI_API_KEY")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = build_tts_payload(model, narration, previous_narration, next_narration)

    for attempt in range(1, 4):
        try:
            r = requests.post(
                url,
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=payload,
                timeout=120,
            )
            print(f"  [gemini-tts:{model}:{GEMINI_VOICE}] รอบ {attempt} -> HTTP {r.status_code}")
            if r.status_code >= 400 and r.status_code != 429:
                print(f"  เนื้อหาตอบกลับ: {r.text[:300]}")
            if r.status_code in (400, 403, 404):
                raise ModelUnavailable(f"HTTP {r.status_code}: {r.text[:200]}")
            if r.status_code == 429:
                wait_s = 35 * attempt
                print(f"  เจอ 429 หน่วงรอ {wait_s} วินาที...")
                time.sleep(wait_s)
                continue
            r.raise_for_status()
            body = r.json()
            parts = body["candidates"][0]["content"]["parts"]
            inline = next((p["inlineData"] for p in parts if "inlineData" in p), None)
            if not inline or not inline.get("data"):
                raise ValueError(f"ไม่พบ inlineData ใน response: {str(body)[:250]}")
            mime_type = inline.get("mimeType", "audio/pcm;rate=24000")
            if attempt == 1:
                print(f"  รูปแบบเสียงจาก API: {mime_type}")
            audio_bytes = base64.b64decode(inline["data"])
            convert_gemini_audio_to_mp3(audio_bytes, mime_type, out_mp3)
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return
            raise ValueError("ไฟล์ MP3 ที่แปลงได้เล็กผิดปกติ (<= 1 KB)")
        except ModelUnavailable:
            raise
        except Exception as e:
            print(f"  [gemini-tts] รอบ {attempt} ล้มเหลว: {type(e).__name__}: {e}")
            if attempt < 3:
                time.sleep(8 * attempt)

    raise RuntimeError(f"Gemini TTS ({model}) ล้มเหลวครบ 3 รอบสำหรับ {out_mp3.name}")


def pick_test_scenes(scenes: list[dict]) -> list[dict]:
    """เลือกฉากแรกและฉากกลางสำหรับทดสอบเสียง โดยใช้บุคลิกเสียงเดียวกัน"""
    if len(scenes) < 2:
        return list(scenes)
    return [scenes[0], scenes[len(scenes) // 2]]


def report_pace(narration: str, dur: float):
    """แสดงอัตราพูดโดยประมาณ (ตัวอักษรไม่รวมช่องว่าง / วินาทีเสียงจริงไม่รวมความเงียบท้าย) ไว้เทียบ v3.6 กับ v3.7"""
    chars = len(re.sub(r"\s", "", narration))
    speech = max(dur - TAIL_PAD, 0.1)
    print(f"  อัตราพูดโดยประมาณ {chars / speech:.1f} ตัวอักษร/วินาที")


def generate_all_gemini(scenes: list[dict]) -> list[tuple[pathlib.Path, float]]:
    global USED_TTS_MODEL
    manifest = load_voice_manifest() if RESUME else {"version": 1, "provider": None, "model": None, "scenes": {}}
    if not RESUME:
        clear_audio_dir()
        manifest = {"version": 1, "provider": None, "model": None, "scenes": {}}
    results = []
    # ถ้ามีฉาก Gemini ที่บันทึกไว้ ให้ล็อกรุ่นเดิมตลอดคลิป
    active_model = manifest.get("model") if manifest.get("provider") == "gemini" else None
    for idx, s in enumerate(scenes):
        p = AUD / f"scene_{s['id']:02d}.mp3"
        previous_text = scenes[idx - 1].get("narration", "") if idx > 0 else ""
        next_text = scenes[idx + 1].get("narration", "") if idx + 1 < len(scenes) else ""
        cached = cached_scene(
            s, "gemini", active_model, manifest, previous_text, next_text
        ) if active_model else None
        if cached:
            print(f"[resume] ข้ามเสียง Gemini ฉาก {s['id']} (มีไฟล์ที่ตรวจสอบแล้ว)")
            results.append(cached)
            continue
        print(f"[Gemini TTS] ฉาก {s['id']}/{len(scenes)} | วิเคราะห์การถ่ายทอดจากเนื้อหา...")
        candidates = [active_model] if active_model else GEMINI_TTS_MODELS
        last_err = None
        for model in candidates:
            try:
                call_gemini_tts_scene(s["narration"], p, model, previous_text, next_text)
                active_model = model
                last_err = None
                break
            except Exception as e:
                last_err = e
                print(f"  รุ่น {model} ใช้ไม่ได้: {e}")
        if last_err is not None:
            raise RuntimeError(f"ทุกรุ่น Gemini TTS ล้มเหลวที่ฉาก {s['id']}: {last_err}")
        pad_tail(p)
        dur = round(probe_duration(p), 2)
        if dur <= 0.3:
            raise RuntimeError(f"ความยาวเสียงฉาก {s['id']} สั้นผิดปกติ ({dur} วิ)")
        print(f"  -> {dur} วิ ({p.stat().st_size} bytes)")
        report_pace(s["narration"], dur)
        record_cached_scene(s, p, dur, "gemini", active_model, previous_text, next_text)
        manifest = load_voice_manifest()
        results.append((p, dur))
        if idx < len(scenes) - 1 and GEMINI_TTS_DELAY > 0:
            print(f"  พัก {GEMINI_TTS_DELAY:.0f} วิ เพื่อรักษาระดับโควตาฟรี...")
            time.sleep(GEMINI_TTS_DELAY)
    USED_TTS_MODEL = active_model
    return results

async def edge_tts_scene(text: str, path: pathlib.Path):
    for attempt in range(1, 4):
        try:
            await edge_tts.Communicate(text, EDGE_VOICE, rate=RATE, pitch=PITCH).save(str(path))
            if path.exists() and path.stat().st_size > 1000:
                return
            print(f"  [edge-tts] รอบ {attempt}: ไฟล์เสียงว่าง/เล็กผิดปกติ")
        except Exception as e:
            print(f"  [edge-tts] รอบ {attempt}: {type(e).__name__}: {e}")
        await asyncio.sleep(3 * attempt)
    raise RuntimeError(f"edge-tts ล้มเหลว: {path.name}")


async def generate_all_edge(scenes: list[dict]) -> list[tuple[pathlib.Path, float]]:
    manifest = load_voice_manifest() if RESUME else {"version": 1, "provider": None, "model": None, "scenes": {}}
    if not RESUME or manifest.get("provider") != "edge":
        # เมื่อ Gemini ล้มเหลว ต้องล้างเสียง Gemini ทั้งหมดก่อนใช้ Edge เพื่อไม่ให้เสียงต่างผู้ให้บริการปะปน
        clear_audio_dir()
        manifest = {"version": 1, "provider": "edge", "model": EDGE_VOICE, "scenes": {}}
        save_voice_manifest(manifest)
    results = []
    for s in scenes:
        p = AUD / f"scene_{s['id']:02d}.mp3"
        cached = cached_scene(s, "edge", manifest=manifest)
        if cached:
            print(f"[resume] ข้ามเสียง Edge ฉาก {s['id']} (มีไฟล์ที่ตรวจสอบแล้ว)")
            results.append(cached)
            continue
        print(f"[edge-tts:{EDGE_VOICE}] ฉาก {s['id']}/{len(scenes)}...")
        await edge_tts_scene(s["narration"], p)
        pad_tail(p)
        dur = round(probe_duration(p), 2)
        if dur <= 0.3:
            raise RuntimeError(f"ความยาวเสียงฉาก {s['id']} สั้นผิดปกติ ({dur} วิ)")
        print(f"  -> {dur} วิ ({p.stat().st_size} bytes)")
        report_pace(s["narration"], dur)
        record_cached_scene(s, p, dur, "edge", EDGE_VOICE)
        manifest = load_voice_manifest()
        results.append((p, dur))
    return results


def run_voice_qc_and_alignment(scenes, results, provider):
    """ตรวจเสียงจริงรายฉาก; Retry เฉพาะฉาก และสร้าง Alignment เมื่อ QC ผ่าน"""
    if os.getenv("VOICE_QC_ENABLED", "1") != "1":
        print("[Voice QC] ปิดด้วย VOICE_QC_ENABLED=0")
        return results

    max_retries = max(0, int(os.getenv("VOICE_QC_MAX_RETRIES", "2")))
    checked_results = list(results)
    failed = []
    for idx, (scene, item) in enumerate(zip(scenes, checked_results)):
        path, duration = item
        report = voice_qc.check_scene(
            scene["id"], scene.get("narration", ""), path, scene.get("keywords") or []
        )
        retry = 0
        while report["status"] != "PASS" and retry < max_retries:
            retry += 1
            print(f"[Voice QC] ฉาก {scene['id']} ไม่ผ่าน -> สร้างเสียงใหม่ครั้งที่ {retry}/{max_retries}")
            if provider == "gemini":
                model = USED_TTS_MODEL or GEMINI_TTS_MODEL
                prev = scenes[idx - 1].get("narration", "") if idx > 0 else ""
                nxt = scenes[idx + 1].get("narration", "") if idx + 1 < len(scenes) else ""
                call_gemini_tts_scene(scene["narration"], path, model, prev, nxt)
            else:
                asyncio.run(edge_tts_scene(scene["narration"], path))
            pad_tail(path)
            duration = round(probe_duration(path), 2)
            checked_results[idx] = (path, duration)
            report = voice_qc.check_scene(
                scene["id"], scene.get("narration", ""), path, scene.get("keywords") or []
            )
        if report["status"] != "PASS":
            failed.append(int(scene["id"]))

    if failed:
        raise RuntimeError(f"Voice QC ยังไม่ผ่านฉาก {failed}")

    # Alignment ใช้ไฟล์เสียงที่ผ่าน QC เท่านั้น; เมื่อ Alignment ล้มเหลว Subtitle ใช้ Legacy fallback
    if os.getenv("SUBTITLE_ALIGNMENT_ENABLED", "1") == "1":
        for scene, (path, duration) in zip(scenes, checked_results):
            try:
                speech_alignment.create_alignment(
                    int(scene["id"]), scene.get("narration", ""), str(path), float(duration)
                )
                print(f"[Alignment] ฉาก {scene['id']}: PASS")
            except Exception as exc:
                (pathlib.Path("output/alignment")).mkdir(parents=True, exist_ok=True)
                (pathlib.Path("output/alignment") / f"scene_{int(scene['id']):02d}.json").unlink(missing_ok=True)
                print(f"WARNING: Alignment ฉาก {scene['id']} ล้มเหลว ({exc}) -> ใช้ Legacy Subtitle")
    summary = {
        "status": "PASS", "provider": provider,
        "scenes": [int(x["id"]) for x in scenes],
        "retry_limit": max_retries,
    }
    qdir = pathlib.Path("output/voice_qc")
    qdir.mkdir(parents=True, exist_ok=True)
    (qdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return checked_results


def main():
    script_path = OUT / "script.json"
    if not script_path.exists():
        sys.exit("ไม่พบ output/script.json (ต้องรันขั้น 1 ก่อน)")

    data = json.loads(script_path.read_text(encoding="utf-8"))
    scenes = data["scenes"]
    test = "--test" in sys.argv
    if RESUME and not test and voice_already_done(data):
        print(f"[resume] เสียงครบแล้วจากรอบก่อน ({data.get('voice_provider')}, {data['total_duration']} วิ) ข้ามขั้นสร้างเสียง")
        return
    if test:
        scenes = pick_test_scenes(scenes)
        print(f"[โหมดทดสอบเสียง] ฉากที่ใช้: {[s['id'] for s in scenes]} | Natural Emotional Narration")

    manifest = load_voice_manifest() if RESUME else {}
    if RESUME and manifest.get("provider") == "edge":
        provider_used = "edge"
        try:
            results = asyncio.run(generate_all_edge(scenes))
        except Exception as e2:
            sys.exit(f"สร้างเสียงด้วย edge-tts ต่อจากจุดเดิมไม่สำเร็จ: {e2}")
    else:
        provider_used = "gemini"
        try:
            results = generate_all_gemini(scenes)
        except Exception as e:
            print(f"WARNING: Gemini TTS ไม่สำเร็จ ({e}) -> สลับไปสร้างใหม่ทั้งคลิปด้วย edge-tts")
            provider_used = "edge"
            try:
                results = asyncio.run(generate_all_edge(scenes))
            except Exception as e2:
                sys.exit(f"สร้างเสียงล้มเหลวทั้ง Gemini TTS และ edge-tts: {e2}")

    # ตรวจเสียงจริงหลังสร้าง; หาก Gemini QC ไม่ผ่านหลัง Retry ให้ fallback เป็น Edge ทั้งคลิป
    try:
        results = run_voice_qc_and_alignment(scenes, results, provider_used)
    except Exception as qc_error:
        if provider_used == "gemini":
            print(f"WARNING: Gemini Voice QC ไม่ผ่าน ({qc_error}) -> สร้างใหม่ทั้งคลิปด้วย Edge TTS")
            provider_used = "edge"
            try:
                results = asyncio.run(generate_all_edge(scenes))
                results = run_voice_qc_and_alignment(scenes, results, provider_used)
            except Exception as edge_error:
                sys.exit(f"Edge TTS / Voice QC ไม่ผ่าน: {edge_error}")
        else:
            sys.exit(f"Edge TTS / Voice QC ไม่ผ่าน: {qc_error}")

    if test:
        for s, (p, dur) in zip(scenes, results):
            print(f"  ทดสอบ: ฉาก {s['id']} -> {p} {dur} วิ")
        # v3.9: บันทึกฉากทดสอบ (id/เสียง/ความยาว) ให้ขั้น 3 เลือกฉากเดียวกัน และขั้น 4 เรนเดอร์ตัวอย่างพร้อมซับได้
        (OUT / "test_scenes.json").write_text(
            json.dumps([{"id": s["id"], "audio": str(p), "duration": dur} for s, (p, dur) in zip(scenes, results)],
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"เสร็จขั้น 2 (โหมดทดสอบ, {provider_used}) | ไม่ได้เขียนทับ script.json")
        return

    total = 0.0
    for s, (p, dur) in zip(scenes, results):
        s["audio"] = str(p)
        s["duration"] = dur
        total += dur

    total = round(total, 2)
    data["total_duration"] = total
    data["voice_provider"] = provider_used
    data["voice_model"] = USED_TTS_MODEL if provider_used == "gemini" else EDGE_VOICE
    script_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"เสร็จขั้น 2 ({provider_used}) | ความยาวรวม {total:.2f} วินาที")

    if not (MIN_TOTAL_HARD <= total <= MAX_TOTAL_HARD):
        # v6.3.2: บทนี้ใช้ไม่ได้ (สั้น/ยาวเกิน) -> บอกระบบ resume ให้ทิ้งบทนี้ รอบหน้าจะเขียนบทใหม่แทนที่จะทำต่อจากบทเสีย
        try:
            (OUT / "wip").mkdir(parents=True, exist_ok=True)
            (OUT / "wip" / "discard").write_text(f"audio length {total}s out of bounds\n", encoding="utf-8")
        except OSError:
            pass
        sys.exit(f"ความยาวเสียงรวม {total} วิ ออกนอกขอบเขตปลอดภัย ({MIN_TOTAL_HARD}-{MAX_TOTAL_HARD} วิ)")
    if not (MIN_TOTAL_WARN <= total <= MAX_TOTAL_WARN):
        print(f"WARNING: ความยาวรวม {total} วิ นอกช่วงเป้าหมาย {MIN_TOTAL_WARN}-{MAX_TOTAL_WARN} วิ")


if __name__ == "__main__":
    main()
