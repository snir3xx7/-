"""Speech-to-text runner, executed by the studio with a separately installed Python
(faster-whisper or mlx-whisper). It reads one audio file and writes word timings as JSON.

Never downloads anything: the model must already be on disk (local_files_only).
Usage: python whisper_run.py AUDIO OUT_JSON MODEL LANG ENGINE
"""
import json
import sys
import time


def main() -> int:
    audio, out, model, lang, engine = sys.argv[1:6]
    t0 = time.time()
    words = []
    if engine == "mlx":
        import mlx_whisper  # type: ignore
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=model, language=lang or None, word_timestamps=True)
        for seg in r.get("segments", []):
            for w in seg.get("words", []):
                words.append({"w": w["word"].strip(), "s": round(float(w["start"]), 3), "e": round(float(w["end"]), 3),
                              "p": round(float(w.get("probability", 1.0)), 3)})
        info_lang = r.get("language") or lang
    else:
        from faster_whisper import WhisperModel  # type: ignore
        m = WhisperModel(model, device="cpu", compute_type="int8", local_files_only=True)
        segs, info = m.transcribe(audio, language=lang or None, word_timestamps=True, vad_filter=False,
                                  condition_on_previous_text=False)
        for seg in segs:
            for w in seg.words or []:
                words.append({"w": w.word.strip(), "s": round(float(w.start), 3), "e": round(float(w.end), 3),
                              "p": round(float(getattr(w, "probability", 1.0)), 3)})
        info_lang = getattr(info, "language", lang)
    words = [w for w in words if w["w"]]
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"words": words, "language": info_lang, "engine": engine, "model": model,
                   "seconds": round(time.time() - t0, 1)}, f, ensure_ascii=False)
    print(f"OK {len(words)} words")
    return 0


if __name__ == "__main__":
    sys.exit(main())
