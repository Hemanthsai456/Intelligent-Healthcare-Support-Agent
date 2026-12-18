"""IHSA 2.0 Phase 12 voice smoke check (Windows only): speak each question with the offline Windows voices,
transcribe with the configured local Whisper model, and report word error rate and time.

    python -m scripts.voice_smoke [--out data/evaluation/results/voice_smoke.json]

These are synthesized voices in a quiet channel. They say nothing about accents, noise, real microphones,
Hindi or Telugu. The audio is written to a temporary folder and deleted afterwards."""

from __future__ import annotations

import argparse
import json
import platform
import re
import statistics
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.speech.transcription import LocalWhisperTranscriber

SET = Path("data/evaluation/voice/questions_en.json")


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()


def wer(ref: list[str], hyp: list[str]) -> tuple[int, int]:
    """Word edits (substitutions + insertions + deletions) and reference length."""
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1], len(ref)


def synthesize(folder: Path, questions: list[str]) -> list[str]:
    script = folder / "say.ps1"
    lines = ["Add-Type -AssemblyName System.Speech", "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
             "$v = @($s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-*' } | "
             "ForEach-Object { $_.VoiceInfo.Name })", "$v -join '|'"]
    for i, q in enumerate(questions):
        safe = q.replace("'", "''")
        target = f"{folder}\\q{i}_$($n -replace ' ','_').wav"
        lines.append(f"foreach ($n in $v) {{ $s.SelectVoice($n); $s.SetOutputToWaveFile(\"{target}\"); "
                     f"$s.Speak('{safe}') }}")
    lines.append("$s.Dispose()")
    script.write_text("\n".join(lines), encoding="utf-8")
    # Fixed command and our own script file; the questions come from the repo's evaluation set.
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],  # noqa: S603,S607
                         capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[0].split("|")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/evaluation/results/voice_smoke.json")
    args = parser.parse_args()
    questions = json.loads(SET.read_text(encoding="utf-8"))["questions"]
    settings = get_settings()
    t = LocalWhisperTranscriber(settings)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        voices = synthesize(folder, questions)
        t.transcribe((folder / f"q0_{voices[0].replace(' ', '_')}.wav").read_bytes(), "en")  # load the model first
        for i, q in enumerate(questions):
            for v in voices:
                data = (folder / f"q{i}_{v.replace(' ', '_')}.wav").read_bytes()
                start = time.perf_counter()
                r = t.transcribe(data, "en")
                ms = int((time.perf_counter() - start) * 1000)
                edits, n = wer(words(q), words(r.text))
                rows.append({"id": f"V-{i + 1:02d}", "voice": v, "expected": q, "heard": r.text, "word_edits": edits,
                             "words": n, "exact": edits == 0, "audio_ms": r.audio_ms, "ms": ms})
    edits, total = sum(r["word_edits"] for r in rows), sum(r["words"] for r in rows)
    summary = {
        "clips": len(rows), "voices": voices, "word_error_rate": round(edits / total, 4),
        "exact_clips": sum(r["exact"] for r in rows),
        "latency_ms_p50": int(statistics.median(r["ms"] for r in rows)),
        "latency_ms_max": max(r["ms"] for r in rows),
        "real_time_factor_p50": round(statistics.median(r["ms"] / r["audio_ms"] for r in rows), 2),
    }
    meta = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "model_dir": settings.speech_model_dir,
            "compute_type": settings.speech_compute_type, "machine": platform.processor(),
            "python": platform.python_version()}
    Path(args.out).write_text(json.dumps({"meta": meta, "summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    for r in rows:
        if not r["exact"]:
            print(f"{r['id']} {r['voice']}: {r['heard']!r}")


if __name__ == "__main__":
    main()
