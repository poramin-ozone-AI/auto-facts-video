"""เลือกการเคลื่อนไหวภาพแบบปลอดภัยสำหรับวิดีโอแนวตั้ง

ใช้การเคลื่อนกล้องแบบซูม/เลื่อนเป็นค่าเริ่มต้น ส่วนการแยกชั้นภาพจะเปิดใช้
เฉพาะเมื่อมีแผนที่ความลึกที่ผ่านการเตรียมไว้และขนาดตรงกับภาพต้นฉบับ
หากไม่มีข้อมูลดังกล่าว จะถอยกลับไปใช้การเคลื่อนกล้องแบบปกติ
"""
from __future__ import annotations

import hashlib
import pathlib

W, H, FPS = 1080, 1920, 30


def motion_plan(scene: dict, image_path: str | pathlib.Path, duration: float) -> dict:
    """คืนแผนการเคลื่อนไหวที่ทำซ้ำได้และไม่พึ่งบริการภายนอก"""
    image = pathlib.Path(image_path)
    # ตรวจข้อมูลความลึกได้ แต่ renderer รุ่นนี้ยังใช้การเคลื่อนกล้อง 2 มิติเป็นผลลัพธ์
    # เพื่อไม่แสดงผลแยกชั้นที่ยังไม่ได้ผ่านการทดสอบจริง
    depth = scene.get("depth_map")
    depth_ready = False
    if depth:
        from parallax_engine import inspect_depth_map
        ok, _reason = inspect_depth_map(image, depth)
        depth_ready = bool(ok)
    seed = hashlib.sha256(f"{scene.get('id', 0)}:{image.name}".encode()).digest()[0] % 4
    modes = ("zoom-in", "zoom-out", "pan-left", "pan-right")
    return {"mode": modes[seed], "fallback": None, "depth_map_valid": depth_ready}


def zoompan_filter(plan: dict, duration: float) -> str:
    """ตัวกรอง สำหรับ FFmpeg; ค่อย ๆ เคลื่อนภาพอย่างนุ่มนวล"""
    frames = max(1, round(float(duration) * FPS))
    mode = plan.get("mode", "zoom-in")
    if mode == "zoom-out":
        z = "if(eq(on,0),1.08,max(1.0,zoom-0.0008))"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif mode == "pan-left":
        z = "1.08"
        x = "(iw-iw/zoom)*(1-on/{})".format(max(1, frames - 1))
        y = "ih/2-(ih/zoom/2)"
    elif mode == "pan-right":
        z = "1.08"
        x = "(iw-iw/zoom)*on/{}".format(max(1, frames - 1))
        y = "ih/2-(ih/zoom/2)"
    else:
        z = "min(1.0+on*0.0008,1.08)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={FPS}"


def transition_filter(duration: float, is_first: bool, is_last: bool) -> str:
    """ทำขอบฉากให้นุ่มนวลโดยไม่เพิ่มเสียงประกอบ"""
    fade = min(0.22, max(0.08, float(duration) / 8))
    filters = []
    if is_first:
        filters.append(f"fade=t=in:st=0:d={fade:.3f}")
    if is_last:
        filters.append(f"fade=t=out:st={max(0.0, duration-fade):.3f}:d={fade:.3f}")
    return ",".join(filters)
