"""ตรวจความพร้อมของภาพสำหรับการเคลื่อนไหวแบบแยกชั้น

โมดูลนี้ไม่สร้างข้อมูลความลึกปลอมจากภาพ เพราะอาจทำให้ขอบวัตถุผิดรูป
หากไม่มีแผนที่ความลึกที่เตรียมไว้ จะคืนสถานะให้ใช้ซูม/เลื่อนแทนเสมอ
"""
from pathlib import Path


def inspect_depth_map(image_path: str | Path, depth_map_path: str | Path | None) -> tuple[bool, str]:
    if not depth_map_path:
        return False, "ไม่มีแผนที่ความลึก"
    image = Path(image_path)
    depth = Path(depth_map_path)
    if not depth.is_absolute():
        depth = image.parent.parent / depth
    if not image.exists() or not depth.exists():
        return False, "ไม่พบภาพต้นฉบับหรือแผนที่ความลึก"
    try:
        from PIL import Image
        with Image.open(image) as src, Image.open(depth) as dep:
            if src.size != dep.size:
                return False, "ขนาดแผนที่ความลึกไม่ตรงกับภาพ"
            if dep.mode not in ("L", "I", "I;16"):
                return False, "แผนที่ความลึกต้องเป็นภาพระดับเทา"
    except Exception as exc:
        return False, f"อ่านแผนที่ความลึกไม่ได้: {type(exc).__name__}"
    return True, "พร้อมใช้ข้อมูลแยกชั้นภาพ"
