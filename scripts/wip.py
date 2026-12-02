"""v6.3.2: ระบบทำต่อจากจุดที่ล้ม (resume) ผ่าน GitHub Actions cache

แนวคิด: ถ้ารันล้มกลางทาง workflow จะเก็บผลงานที่ทำไปแล้ว (บท เสียง ภาพ) ไว้ใน Actions cache
รอบถัดไปจะดึงกลับมาและข้ามขั้น/ฉากที่ทำเสร็จแล้ว แทนที่จะเริ่มใหม่หมดและเสียโควตาซ้ำ

คำสั่ง (เรียกจาก .github/workflows/daily_video.yml):
  python scripts/wip.py decide            หลังดึง cache: ตัดสินใจว่าจะทำต่อ หรือเริ่มใหม่ (ล้างของเก่า)
  python scripts/wip.py mark --result X   ท้ายงาน: บันทึกสถานะ (success = จบสมบูรณ์ล้างของเก่า, อย่างอื่น = ล้ม เก็บไว้ทำต่อ)

ทำต่อเฉพาะเมื่อ (ไม่เช่นนั้น เริ่มใหม่):
  - รอบก่อนล้ม (ไม่ได้จบสมบูรณ์) และมี output/script.json ที่ใช้ได้
  - ไม่เก่าเกิน RESUME_MAX_HOURS ชั่วโมง (ค่าเริ่มต้น 36)
  - ทำต่อมาแล้วไม่เกิน RESUME_MAX_ATTEMPTS ครั้ง (ค่าเริ่มต้น 3) กันวนซ้ำกับบทที่ผ่านไม่ได้จริง
  - ไม่มีธง output/wip/discard (ขั้น 2 ตั้งธงเมื่อบทใช้ไม่ได้ เช่น เสียงสั้น/ยาวเกินขอบเขต)

เมื่อทำต่อ จะตั้ง RESUME_FROM_WIP=1 ให้ขั้น 1-3 (ผ่าน $GITHUB_ENV) แต่ละขั้นจึงข้ามงานที่เสร็จแล้ว
ไม่แตะ output/topics_history.txt (มี cache แยกของตัวเอง)
โหมดทดสอบ (test_mode) ไม่ใช้ระบบนี้
"""
import argparse
import json
import os
import pathlib
import shutil
import sys
import time

OUT = pathlib.Path("output")
WIP = OUT / "wip"
STATUS = WIP / "status.json"
DISCARD = WIP / "discard"

# สิ่งที่ pipeline สร้างขึ้นเอง (ล้างได้) — ไม่รวม topics_history.txt และ .gitkeep
GENERATED_FILES = ["script.json", "post_info.txt", "test_scenes.json", "output.mp4", "test_output.mp4", "subtitles.srt"]
GENERATED_DIRS = ["audio", "images", "subs", "tmp_clips", "wip", "voice_qc", "alignment"]


def log(msg: str) -> None:
    print(f"[wip] {msg}")


def read_status() -> dict | None:
    try:
        d = json.loads(STATUS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def write_status(d: dict) -> None:
    WIP.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def script_usable() -> tuple[bool, str]:
    """คืน (ใช้ได้ไหม, หัวข้อ)"""
    try:
        d = json.loads((OUT / "script.json").read_text(encoding="utf-8"))
        topic = str(d.get("topic", "")).strip()
        ok = bool(topic) and isinstance(d.get("scenes"), list) and len(d["scenes"]) > 0
        return ok, topic
    except Exception:
        return False, ""


def clean_state() -> None:
    """ล้างผลงานค้างจากรอบก่อน (ไม่แตะ topics_history.txt)"""
    for name in GENERATED_FILES:
        (OUT / name).unlink(missing_ok=True)
    for name in GENERATED_DIRS:
        shutil.rmtree(OUT / name, ignore_errors=True)


def count_done() -> str:
    images = len(list((OUT / "images").glob("scene_*.png"))) if (OUT / "images").is_dir() else 0
    audio = len(list((OUT / "audio").glob("scene_*.mp3"))) if (OUT / "audio").is_dir() else 0
    return f"ภาพที่มี {images} ฉาก, ไฟล์เสียง {audio} ฉาก"


def decide(now: float | None = None) -> bool:
    """คืน True ถ้าจะทำต่อ"""
    now = time.time() if now is None else now
    max_hours = float(os.getenv("RESUME_MAX_HOURS", "36"))
    max_attempts = int(os.getenv("RESUME_MAX_ATTEMPTS", "3"))

    st = read_status()
    usable, topic = script_usable()
    reason = None
    if st is None:
        reason = "ไม่มีงานค้างจากรอบก่อน"
    elif st.get("status") != "failed":
        reason = "รอบก่อนจบสมบูรณ์"
    elif DISCARD.exists():
        reason = "บทรอบก่อนใช้ไม่ได้ (เช่น เสียงสั้น/ยาวเกินขอบเขต) -> เขียนบทใหม่"
    elif (now - float(st.get("saved_at", 0))) / 3600.0 > max_hours:
        reason = f"งานค้างเก่าเกิน {max_hours:g} ชั่วโมง"
    elif int(st.get("resume_count", 0)) >= max_attempts:
        reason = f"ทำต่อมาแล้ว {st.get('resume_count')} ครั้งยังไม่สำเร็จ -> เริ่มบทใหม่"
    elif not usable:
        reason = "ไม่พบ script.json ที่ใช้ได้"

    if reason:
        clean_state()
        write_status({"status": "fresh", "resume_count": 0, "started_at": now})
        log(f"เริ่มรอบใหม่: {reason}")
        return False

    count = int(st.get("resume_count", 0)) + 1
    write_status({**st, "status": "resumed", "resume_count": count, "resumed_at": now})
    log(f"ทำต่อจากรอบที่ล้ม (ครั้งที่ {count}/{max_attempts}) | หัวข้อ: {topic} | {count_done()}")
    env_file = os.getenv("GITHUB_ENV")
    if env_file:
        with open(env_file, "a", encoding="utf-8") as f:
            f.write("RESUME_FROM_WIP=1\n")
    return True


def mark(result: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    st = read_status() or {}
    if result == "success":
        clean_state()  # จบสมบูรณ์: ไม่เก็บของค้าง (วิดีโอถูกเผยแพร่เป็น GitHub Release ไปแล้วก่อนขั้นนี้)
        write_status({"status": "done", "saved_at": now, "resume_count": 0})
        log("จบสมบูรณ์ ล้างงานค้าง")
        return
    _, topic = script_usable()
    write_status({
        "status": "failed",
        "saved_at": now,
        "resume_count": int(st.get("resume_count", 0)),
        "topic": topic,
        "job_result": result,
    })
    log(f"รอบนี้ไม่สำเร็จ ({result}) เก็บงานค้างไว้ทำต่อ | หัวข้อ: {topic or '-'} | {count_done()}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["decide", "mark"])
    ap.add_argument("--result", default="failure")
    ap.add_argument("--force", action="store_true", help="อนุญาตให้ล้างไฟล์ใน output/ นอก GitHub Actions")
    a = ap.parse_args()
    if os.getenv("GITHUB_ACTIONS") != "true" and not a.force:
        sys.exit("wip.py ออกแบบให้รันใน GitHub Actions เท่านั้น (จะล้างไฟล์ใน output/) ใช้ --force ถ้าต้องการรันในเครื่อง")
    OUT.mkdir(exist_ok=True)
    if a.command == "decide":
        decide()
    else:
        mark(a.result)


if __name__ == "__main__":
    main()
