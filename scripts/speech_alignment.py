"""Build subtitle cue timings anchored to speech-recognition segment boundaries.

This is segment-level timing, not phoneme/word forced alignment. Thai forced-alignment
models are not assumed available. The script text remains authoritative; cue boundaries
are distributed within ASR speech segments and validated before use.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from voice_qc import transcribe

OUT = Path("output")
ALIGN_DIR = OUT / "alignment"
MAX_CHARS = 17

def split_chunks(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    # Reuse the established Thai subtitle chunker so cue boundaries never split
    # a Thai grapheme/word differently from the legacy subtitle layout.
    import subtitles
    return [chunk for chunk, _ in subtitles.make_chunks(text, [], max_chars=max_chars)]

def create_alignment(scene_id: int, narration: str, audio_path: str, duration: float) -> dict:
    qc_path = OUT / "voice_qc" / f"scene_{int(scene_id):02d}.json"
    if qc_path.is_file():
        asr = json.loads(qc_path.read_text(encoding="utf-8"))
    else:
        asr = transcribe(audio_path)
    segments = [s for s in asr.get("segments", []) if s["end"] > s["start"] and s["text"].strip()]
    chunks = split_chunks(narration)
    if not segments or not chunks:
        raise RuntimeError("ไม่พบช่วงเสียงพูดหรือข้อความสำหรับ Alignment")
    # Map script cue character positions onto Whisper's detected speech segments.
    # Segment start/end are audio-derived; interpolation is only within each segment.
    script_weights = [max(1, len(re.sub(r"\\s", "", c))) for c in chunks]
    asr_weights = [max(1, len(re.sub(r"\\s", "", s["text"]))) for s in segments]
    asr_total = float(sum(asr_weights))
    if asr_total <= 0:
        raise RuntimeError("ASR ไม่มีข้อความสำหรับจับเวลา")
    boundaries = []
    acc = 0.0
    for seg, weight in zip(segments, asr_weights):
        boundaries.append((acc / asr_total, (acc + weight) / asr_total,
                           float(seg["start"]), min(float(duration), float(seg["end"]))))
        acc += weight

    def time_at(fraction: float) -> float:
        fraction = min(1.0, max(0.0, fraction))
        for f0, f1, t0, t1 in boundaries:
            if fraction <= f1 or (f0, f1) == boundaries[-1][:2]:
                ratio = 0.0 if f1 <= f0 else (fraction - f0) / (f1 - f0)
                return t0 + min(1.0, max(0.0, ratio)) * max(0.0, t1 - t0)
        return boundaries[-1][3]

    total_weight = float(sum(script_weights))
    cues, cumulative, previous_end = [], 0.0, speech_start
    for chunk, weight in zip(chunks, script_weights):
        start_fraction = cumulative / total_weight
        cumulative += weight
        end_fraction = cumulative / total_weight
        cue_start = max(previous_end, time_at(start_fraction))
        cue_end = time_at(end_fraction)
        if cue_end <= cue_start:
            cue_end = cue_start + 0.08
        if cue_end > float(duration):
            raise RuntimeError("เสียงสั้นเกินกว่าจะจัด Timestamp ให้ทุก cue")
        cues.append({"text": chunk, "start": round(cue_start, 3), "end": round(cue_end, 3)})
        previous_end = cue_end
    for c in cues:
        if c["start"] < 0 or c["end"] <= c["start"] or c["end"] > float(duration) + 0.02:
            raise RuntimeError("Timestamp ไม่อยู่ในขอบเขตเสียง")
    payload = {
        "scene_id": int(scene_id), "alignment_status": "PASS",
        "method": "whisper_segment_anchored",
        "note": "Timestamp อิงขอบเขต speech segments จาก Whisper และ interpolate ภายใน segment; ไม่ใช่ forced alignment ระดับคำ",
        "duration": round(float(duration), 3), "cues": cues,
    }
    ALIGN_DIR.mkdir(parents=True, exist_ok=True)
    (ALIGN_DIR / f"scene_{int(scene_id):02d}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--scene-id", type=int, required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--audio", required=True)
    p.add_argument("--duration", type=float, required=True)
    a = p.parse_args()
    print(json.dumps(create_alignment(a.scene_id, a.text, a.audio, a.duration), ensure_ascii=False))
