# AUTO_FACTS_VIDEO v7.3 — Implementation Notes

## Added
- Thai ASR Voice Accuracy QC with `faster-whisper` (`small`, multilingual, language forced to `th`).
- Per-scene CER and ASR confidence checks, plus strict presence checks for script keywords.
- Up to two same-provider retries for a failing scene. If Gemini still fails, regenerate the entire clip with Edge TTS; if Edge fails QC, stop the workflow.
- Per-scene reports under `output/voice_qc/` and alignment data under `output/alignment/`.
- Subtitle timing mapped onto Whisper-detected speech segment boundaries. The original narration remains the subtitle text source.
- Subtitle rendering automatically falls back to the v7.1 proportional timing and silence-snap path if alignment is unavailable or invalid.
- Final QC checks Voice QC reports and alignment timestamp bounds.

## Important accuracy limitation
The alignment implementation is **Whisper segment-anchored interpolation**, not phoneme-level or word-level forced alignment. It uses the ASR-detected speech segment boundaries and maps subtitle cue positions within those intervals. This should improve on a single whole-scene character-proportional estimate, but it does not guarantee exact word-onset timing. A Thai-capable forced-alignment model can be added later after it is validated on the project's actual TTS voices.

## Defaults
- `VOICE_QC_ENABLED=1`
- `VOICE_QC_MODEL=small`
- `VOICE_QC_DEVICE=cpu`
- `VOICE_QC_COMPUTE_TYPE=int8`
- `VOICE_QC_MAX_RETRIES=2`
- `VOICE_QC_MAX_CER=0.12` (initial operational threshold; calibrate using real Thai Gemini/Edge samples)
- `VOICE_QC_STRICT_KEYWORDS=1`
- `SUBTITLE_ALIGNMENT_ENABLED=1`
- `SUBTITLE_ALIGNMENT_FALLBACK=1`

## Validation performed in this build
- Python syntax compilation for all scripts: PASS.
- GitHub Actions workflow YAML parse: PASS.
- Utility smoke checks for CER and alignment/subtitle handoff: PASS.
- Full TTS/ASR integration test: not run in this environment because `edge-tts` and `faster-whisper` runtime dependencies/model weights are not installed here. The GitHub Actions workflow installs dependencies and caches the Whisper model.

## v7.3 Dynamic Character Behavior
- Expanded character prompt contract for full-body pose, facial expression, subject/environment interaction and action variety.
- Added evidence-gated temperature/weather/force reactions; the prompt explicitly forbids inventing unsupported conditions.
- Added distinct ORBI movement/expression requirements.
- Strengthened image-generation prompt so actions are rendered as readable still-frame silhouettes and environmental cues.
- No animation/video-motion generation was added; each scene remains a still image in the existing render pipeline.
