"""Downloads the voice input models (about 111 MB) at pinned versions and checks each file. Run once:
python -m scripts.download_speech_model

TinyASR by Telegram (Apache-2.0): English, Hindi and Telugu models, the language detector, the speech finder and
the engine. The files go to SPEECH_MODEL_DIR (default backend/.local/models/tinyasr)."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

from app.core.config import get_settings
from app.speech.tinyasr import ENGINE, SHA256

MODELS_URL = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/688bb321efd4609a4ff1378647faba0a6ce4e48e/models/"
ENGINE_URL = "https://raw.githubusercontent.com/dkaraush/tinyasr/82df8aaa266baacd80f54f80459028dd24e55b31/web/"


def main() -> None:
    folder = Path(get_settings().speech_model_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in SHA256.items():
        target = folder / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            print(f"{name}: already there")
            continue
        url = (ENGINE_URL if name == ENGINE else MODELS_URL) + name
        with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - fixed https addresses above
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f"{name}: the download is not the expected file. Nothing was saved for it.")
        partial = target.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(target)
        print(f"{name}: {len(data) / 1_000_000:.1f} MB")


if __name__ == "__main__":
    main()
