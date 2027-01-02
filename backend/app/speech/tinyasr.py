"""TinyASR, Telegram's small speech recognition models, run inside this process.

The engine is the project's own WebAssembly build, run by wasmtime. WebAssembly code can only use the memory it is
given: it can't open files or use the network, and it needs no compiler or system library on Windows or Linux. Each
language has its own model file, loaded on first use. Every file is checked against a pinned SHA-256 before use.

Engine: https://github.com/dkaraush/tinyasr (Apache-2.0). Models: https://huggingface.co/TelegramMessenger/TinyASR
(Apache-2.0). Download them with `python -m scripts.download_speech_model`."""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
import time
from pathlib import Path

ENGINE = "tinyasr-relaxed.wasm"
VAD = "silero_vad.onnx.gz"
DETECTOR = "tinylid.bin.gz"
MODELS = {"en": "en-ru-uk.tzf.gz", "hi": "hi-mr-ur.tzf.gz", "te": "ta-te-kn-ml.tzf.gz"}
SHA256 = {
    ENGINE: "02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d",
    VAD: "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
    DETECTOR: "40237963d6012b31ac8a62a3efe887f0a1a1a07ed6dd99bf0b3e48b739029876",
    MODELS["en"]: "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53",
    MODELS["hi"]: "e3e961db0dfb0fc7508b70015280a1e7aae97d5a458840ca08b7d475e59a94ed",
    MODELS["te"]: "650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853",
}
MEMORY_LIMIT = 1024 * 1024 * 1024  # bytes the engine may use; about 200 MB with all three languages loaded
_ERROR_BYTES = 512


class EngineError(Exception):
    """A file is missing or not the pinned one, or the engine refused or stopped."""


def join_words(words: list[dict]) -> str:
    """The engine's words as text. "join" means no space before the word."""
    parts = []
    for i, word in enumerate(words):
        if i and not word.get("join"):
            parts.append(" ")
        parts.append(word["text"])
    return "".join(parts).strip()


class TinyAsr:
    """One engine with its loaded models. Not thread-safe: the caller runs one call at a time. After an
    EngineError from a call, drop the object and make a new one."""

    def __init__(self, folder: Path) -> None:
        import wasmtime

        self._folder = folder
        engine = wasmtime.Engine()
        self._store = wasmtime.Store(engine)
        self._store.set_limits(memory_size=MEMORY_LIMIT)
        module = wasmtime.Module(engine, self._read(ENGINE))
        clock = wasmtime.Func(self._store, wasmtime.FuncType([], [wasmtime.ValType.f64()]), time.monotonic)
        self._exports = wasmtime.Instance(self._store, module, [clock]).exports(self._store)
        self._memory = self._exports["memory"]
        self._failure = wasmtime.WasmtimeError, wasmtime.Trap
        self._vad = self._read(VAD)
        self._models: dict[str, int] = {}
        self._detector = 0

    def _read(self, name: str) -> bytes:
        try:
            data = (self._folder / name).read_bytes()
        except OSError as exc:
            raise EngineError(f"missing {name}") from exc
        if hashlib.sha256(data).hexdigest() != SHA256[name]:
            raise EngineError(f"unexpected contents in {name}")
        return gzip.decompress(data) if name.endswith(".gz") else data

    def _call(self, name: str, *args: int | float):
        try:
            return self._exports[name](self._store, *args)
        except self._failure as exc:
            raise EngineError(f"{name} stopped") from exc

    def _put(self, data: bytes) -> tuple[int, int]:
        pointer = self._call("tinyasr_alloc", len(data)) & 0xFFFFFFFF
        self._memory.write(self._store, data, pointer)
        return pointer, len(data)

    def _free(self, *buffers: tuple[int, int]) -> None:
        for pointer, size in buffers:
            self._call("tinyasr_dealloc", pointer, size)

    def _text(self, pointer: int) -> str:
        pointer &= 0xFFFFFFFF
        end = self._memory.data_len(self._store)
        out = bytearray()
        while pointer < end:
            chunk = bytes(self._memory.read(self._store, pointer, min(pointer + 4096, end)))
            stop = chunk.find(b"\0")
            if stop >= 0:
                return (out + chunk[:stop]).decode("utf-8", "replace")
            out += chunk
            pointer += len(chunk)
        raise EngineError("unterminated text")

    def _model(self, language: str) -> int:
        if language not in self._models:
            model, vad = self._put(self._read(MODELS[language])), self._put(self._vad)
            error = self._put(bytes(_ERROR_BYTES))
            handle = self._call("tinyasr_load", *model, *vad, *error)
            if not handle:
                raise EngineError(self._text(error[0]))
            self._free(model, vad, error)
            self._models[language] = handle
        return self._models[language]

    def transcribe(self, samples: bytes, language: str, hint: str | None = None) -> str:
        """Text of mono 16 kHz little-endian float32 audio."""
        model = self._model(language)
        code, error = self._put(language.encode() + b"\0"), self._put(bytes(_ERROR_BYTES))
        job = self._call("tinyasr_file_new", model, code[0], 0, *error)  # 0: the engine's default search width
        if not job:
            raise EngineError(self._text(error[0]))
        self._free(code, error)
        if hint:
            context = self._put(hint.encode() + b"\0")
            self._call("tinyasr_file_set_context", job, context[0], 0, 0, 0.0)  # 0.0: the default strength
            self._free(context)
        audio = self._put(samples)
        self._call("tinyasr_file_push", job, audio[0], len(samples) // 4)
        self._free(audio)
        self._call("tinyasr_file_finish", job)
        words: list[dict] = []
        while piece := self._call("tinyasr_file_next", job):
            words += json.loads(self._text(piece))
        self._call("tinyasr_file_free", job)
        return join_words(words)

    def detect(self, samples: bytes) -> tuple[str | None, float]:
        """Which of the languages in MODELS is spoken and how sure the detector is (0 to 1); None without speech."""
        if not self._detector:
            model, vad = self._put(self._read(DETECTOR)), self._put(self._vad)
            self._detector = self._call("tinylid_load", *model)
            if not self._detector or self._call("tinylid_set_vad", self._detector, *vad) != 0:
                raise EngineError("language detector not loaded")
            self._free(model, vad)
        audio, codes = self._put(samples), self._put(",".join(MODELS).encode() + b"\0")
        found, chance = self._put(bytes(32)), self._put(struct.pack("<f", 0))
        heard = self._call("tinylid_detect", self._detector, audio[0], len(samples) // 4, codes[0], *found, chance[0])
        language = self._text(found[0]) if heard == 1 else None
        sure = struct.unpack("<f", bytes(self._memory.read(self._store, chance[0], chance[0] + 4)))[0]
        self._free(audio, codes, found, chance)
        return (language, sure) if language in MODELS else (None, 0.0)
