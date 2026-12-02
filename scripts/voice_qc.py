"""Voice Accuracy QC: Thai ASR + conservative script comparison."""
from __future__ import annotations
import json, os, re, unicodedata
from pathlib import Path

OUT = Path("output")
QC_DIR = OUT / "voice_qc"
MODEL_NAME = os.getenv("VOICE_QC_MODEL", "small")
MAX_CER = float(os.getenv("VOICE_QC_MAX_CER", "0.12"))
MIN_CONFIDENCE = float(os.getenv("VOICE_QC_MIN_AVG_LOGPROB", "-1.2"))
_MODEL = None

def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text or ""))
    text = text.translate(str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789"))
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[.,!?;:，。！？；：ๆฯ…“”\"'()（）\[\]{}\-–—]", "", text)
    # Keep Thai and Latin characters/digits; ignore decorative symbols only.
    return "".join(ch for ch in text if ch.isalnum() or "\u0e00" <= ch <= "\u0e7f")

def cer(reference: str, hypothesis: str) -> float:
    a, b = normalize_text(reference), normalize_text(hypothesis)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j-1] + (ca != cb)))
        prev = cur
    return prev[-1] / len(a)

def transcribe(audio_path: str | Path) -> dict:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("ไม่พบ faster-whisper: ติดตั้ง requirements.txt ใหม่") from exc
    device = os.getenv("VOICE_QC_DEVICE", "cpu")
    compute = os.getenv("VOICE_QC_COMPUTE_TYPE", "int8")
    global _MODEL
    if _MODEL is None:
        _MODEL = WhisperModel(MODEL_NAME, device=device, compute_type=compute)
    model = _MODEL
    segments, info = model.transcribe(
        str(audio_path), language="th", task="transcribe",
        beam_size=5, vad_filter=True, word_timestamps=False,
        condition_on_previous_text=False,
    )
    rows = []
    for seg in segments:
        txt = (seg.text or "").strip()
        if txt:
            rows.append({
                "start": max(0.0, float(seg.start)),
                "end": max(float(seg.start), float(seg.end)),
                "text": txt,
                "avg_logprob": float(getattr(seg, "avg_logprob", -99.0)),
                "no_speech_prob": float(getattr(seg, "no_speech_prob", 0.0)),
            })
    transcript = "".join(x["text"] for x in rows)
    return {"language": getattr(info, "language", "th"), "segments": rows, "transcript": transcript}

def check_scene(scene_id: int, narration: str, audio_path: str | Path, keywords=None) -> dict:
    result = transcribe(audio_path)
    score = cer(narration, result["transcript"])
    transcript_norm = normalize_text(result["transcript"])
    missing_keywords = [
        str(k) for k in (keywords or [])
        if normalize_text(str(k)) and normalize_text(str(k)) not in transcript_norm
    ]
    avg_logprob = (
        sum(x["avg_logprob"] for x in result["segments"]) / len(result["segments"])
        if result["segments"] else -99.0
    )
    no_speech = not bool(normalize_text(result["transcript"]))
    strict_keywords = os.getenv("VOICE_QC_STRICT_KEYWORDS", "1") == "1"
    status = "PASS" if (
        not no_speech and score <= MAX_CER and avg_logprob >= MIN_CONFIDENCE
        and (not strict_keywords or not missing_keywords)
    ) else "FAIL"
    payload = {
        "scene_id": int(scene_id), "status": status, "model": MODEL_NAME,
        "cer": round(score, 4), "avg_logprob": round(avg_logprob, 4),
        "missing_keywords": missing_keywords,
        "reference": narration, "transcript": result["transcript"],
        "segments": result["segments"],
    }
    QC_DIR.mkdir(parents=True, exist_ok=True)
    (QC_DIR / f"scene_{int(scene_id):02d}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[Voice QC] ฉาก {scene_id}: {status} | CER={score:.1%} | ASR={result['transcript'][:100]}")
    return payload
