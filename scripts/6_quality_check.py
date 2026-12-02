"""ขั้น 6: ตรวจไฟล์ MP4 สุดท้าย (ไม่เรียก API ภายนอก)

ล้มเมื่อ: ไม่มี stream, ความละเอียดไม่ใช่ 1080x1920, FPS ไม่ใช่ 30, ความยาวผิดปกติ
เตือนเท่านั้น (v6.1): codec/channels ผิดคาด, ความยาวเกิน 180 วินาที (เพดาน Shorts), ความดังเสียงห่างจาก -14 LUFS เกิน 2 LU
"""
import hashlib
import os
import json
import pathlib
import re
import subprocess
import sys

from PIL import Image

VIDEO = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "output/output.mp4")
MAX_SHORTS_SECONDS = 180.0
TARGET_LUFS, LUFS_TOLERANCE = -14.0, 2.0


def run(args):
    return subprocess.run(args, capture_output=True, text=True)


def measure_lufs(path: pathlib.Path):
    """คืนค่า Integrated Loudness (LUFS) หรือ None ถ้าวัดไม่ได้"""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    m = re.findall(r"^\s*I:\s*(-?[0-9.]+)\s*LUFS", r.stderr, re.M)
    return float(m[-1]) if m else None



def check_scene_assets(video_path: pathlib.Path):
    """ตรวจความสมบูรณ์/สัดส่วนภาพฉาก และเตือนภาพซ้ำแบบ byte-identical (ไม่ตัดสินเนื้อหาหรือตัวหนังสือในภาพ)"""
    warnings = []
    image_dir = video_path.parent / "images"
    if image_dir.is_dir():
        images = sorted(image_dir.glob("scene_*.png"))
        seen = {}
        for path in images:
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                with Image.open(path) as im:
                    im.verify()
                with Image.open(path) as im:
                    if im.size != (1080, 1920):
                        warnings.append(f"ภาพ {path.name} มีขนาด {im.width}x{im.height} (คาด 1080x1920)")
                if digest in seen:
                    warnings.append(f"ภาพซ้ำกันทุกพิกเซล: {seen[digest]} และ {path.name}")
                else:
                    seen[digest] = path.name
            except Exception as e:
                warnings.append(f"ภาพฉาก {path.name} เปิด/ตรวจสอบไม่ได้: {e}")
        if images:
            print(f"Image QC: ตรวจภาพฉาก {len(images)} ไฟล์")
    script_path = video_path.parent / "script.json"
    if script_path.is_file():
        try:
            data = json.loads(script_path.read_text(encoding="utf-8"))
            long_scenes = [
                (scene.get("id", "?"), float(scene.get("duration", 0)))
                for scene in data.get("scenes", [])
                if float(scene.get("duration", 0) or 0) > 5.0
            ]
            for scene_id, duration in long_scenes:
                warnings.append(f"ฉาก {scene_id} ยาว {duration:.1f} วินาที (เป้าหมาย 2–4 วินาที; ตรวจว่าควรแบ่งฉากหรือไม่)")
        except Exception as e:
            warnings.append(f"อ่าน scene timing จาก script.json ไม่ได้: {e}")
    return warnings



def check_voice_artifacts(video_path: pathlib.Path):
    """ตรวจผล Voice QC และ Timestamp ของฉากที่ถูกเรนเดอร์"""
    errors, warnings = [], []
    script_path = video_path.parent / "script.json"
    if not script_path.is_file():
        return errors, warnings
    try:
        script = json.loads(script_path.read_text(encoding="utf-8"))
        scenes = script.get("scenes", [])
        if "test" in video_path.name.lower():
            test_path = video_path.parent / "test_scenes.json"
            if test_path.is_file():
                ids = {int(x["id"]) for x in json.loads(test_path.read_text(encoding="utf-8"))}
                scenes = [s for s in scenes if int(s.get("id", -1)) in ids]
        for scene in scenes:
            sid = int(scene["id"])
            qcp = video_path.parent / "voice_qc" / f"scene_{sid:02d}.json"
            if os.getenv("VOICE_QC_ENABLED", "1") == "1":
                try:
                    qcd = json.loads(qcp.read_text(encoding="utf-8"))
                    if qcd.get("status") != "PASS":
                        errors.append(f"Voice QC ฉาก {sid} ไม่ผ่าน")
                except Exception:
                    errors.append(f"ไม่พบ/อ่าน Voice QC ฉาก {sid} ไม่ได้")
            ap = video_path.parent / "alignment" / f"scene_{sid:02d}.json"
            if os.getenv("SUBTITLE_ALIGNMENT_ENABLED", "1") == "1":
                if not ap.is_file():
                    warnings.append(f"ไม่มี Alignment ฉาก {sid} -> Subtitle ใช้ Legacy fallback")
                else:
                    try:
                        ad = json.loads(ap.read_text(encoding="utf-8"))
                        duration = float(scene.get("duration", 0))
                        for cue in ad.get("cues", []):
                            a, b = float(cue["start"]), float(cue["end"])
                            if a < 0 or b <= a or b > duration + 0.03:
                                raise ValueError("timestamp out of range")
                    except Exception:
                        warnings.append(f"Alignment ฉาก {sid} ไม่สมบูรณ์ -> Subtitle ใช้ Legacy fallback")
    except Exception as exc:
        warnings.append(f"ตรวจ Voice/Alignment artifacts ไม่สำเร็จ: {exc}")
    return errors, warnings


def main():
    if not VIDEO.exists():
        sys.exit(f"ไม่พบไฟล์ {VIDEO}")
    r = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(VIDEO)])
    if r.returncode:
        sys.exit(r.stderr)
    d = json.loads(r.stdout)
    streams = d.get("streams", [])
    vs = [x for x in streams if x.get("codec_type") == "video"]
    aus = [x for x in streams if x.get("codec_type") == "audio"]
    errors, warnings = [], []
    if not vs or not aus:
        errors.append("ขาด video/audio stream")
    else:
        v, a = vs[0], aus[0]
        if (v.get("width"), v.get("height")) != (1080, 1920):
            errors.append(f"ความละเอียดผิด: {v.get('width')}x{v.get('height')}")
        if v.get("codec_name") != "h264":
            warnings.append(f"Video codec={v.get('codec_name')} (คาด h264)")
        rate = v.get("avg_frame_rate", "0/1")
        try:
            num, den = rate.split("/")
            fps = float(num) / float(den)
            if abs(fps - 30) > 0.1:
                errors.append(f"FPS ผิด: {fps:.3f} (คาด 30)")
        except Exception:
            warnings.append(f"อ่าน FPS ไม่ได้: {rate}")
        if a.get("codec_name") != "aac":
            warnings.append(f"Audio codec={a.get('codec_name')} (คาด aac)")
        if a.get("channels", 0) > 2:
            warnings.append("เสียงมีมากกว่า 2 channels")
    dur = float(d.get("format", {}).get("duration", 0) or 0)
    if dur <= 1:
        errors.append("ระยะเวลาวิดีโอผิดปกติ")
    is_test = "test" in VIDEO.name.lower()
    if not is_test and dur > MAX_SHORTS_SECONDS:
        warnings.append(f"ความยาว {dur:.0f} วิ เกิน {MAX_SHORTS_SECONDS:.0f} วิ (เกินเพดาน Shorts)")
    warnings.extend(check_scene_assets(VIDEO))
    voice_errors, voice_warnings = check_voice_artifacts(VIDEO)
    errors.extend(voice_errors)
    warnings.extend(voice_warnings)
    if not errors and not is_test:
        lufs = measure_lufs(VIDEO)
        if lufs is None:
            warnings.append("วัดความดังเสียงไม่ได้")
        elif abs(lufs - TARGET_LUFS) > LUFS_TOLERANCE:
            warnings.append(f"ความดังเสียง {lufs:.1f} LUFS ห่างจากเป้า {TARGET_LUFS:.0f} LUFS เกิน {LUFS_TOLERANCE:.0f} LU")
    if errors:
        print("QC FAILED:", *errors, sep="\n- ")
        sys.exit(1)
    print(f"QC PASS: {VIDEO} | {dur:.2f}s | 1080x1920")
    for x in warnings:
        print("QC WARNING:", x)


if __name__ == "__main__":
    main()
