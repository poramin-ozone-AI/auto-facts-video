"""ขั้น 6: ตรวจไฟล์ MP4 สุดท้าย (ไม่เรียก API ภายนอก)

ล้มเมื่อ: ไม่มี stream, ความละเอียดไม่ใช่ 1080x1920, FPS ไม่ใช่ 30, ความยาวผิดปกติ
เตือนเท่านั้น (v6.1): codec/channels ผิดคาด, ความยาวเกิน 180 วินาที (เพดาน Shorts), ความดังเสียงห่างจาก -14 LUFS เกิน 2 LU
"""
import json
import pathlib
import re
import subprocess
import sys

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
