# IHSA 2.0 Phase 12: voice input and read-aloud for the assistant

**Date:** 2026-12-18 · **Scope:** speech to text for chat questions, answers read aloud · **Data:** synthetic only

> **Changed on 2027-01-02: the speech model is now TinyASR (Telegram), not Whisper.** Why, and the measurements:
> [section 8](#8-the-change-to-tinyasr-2027-01-02). Sections 3, 4 and 7 describe the first version and its
> results with Whisper, kept as they were.

The assistant can now be used by voice. A person presses **Speak**, asks the question, presses **Stop**, checks
the text the server heard, and sends it as an ordinary chat message. Answers can be read aloud, one at a time or
automatically. Speech is turned into text **on the IHSA server** by a local model, so audio never goes to another
company's service.

This is voice input for the existing assistant, not a phone or call-centre system. It does not change what the
assistant may say or do: a spoken question gets exactly the same routing, tools, permission checks, citations and
refusals as a typed one.

## 1. How it works

```
Browser                                   IHSA API (FastAPI)                         Local model
-------                                   ------------------                         -----------
Speak  -> microphone permission
          MediaRecorder (WebM/Opus,
          Ogg/Opus or MP4)
Stop   -> POST /chat/transcriptions  -->  size limit (middleware + route)
          (multipart, + chat language)    check the bytes are audio (WebM/Ogg/WAV/MP4/MP3)
                                          per-user rate limit
                                          decode in memory (PyAV), length limit  -->  TinyASR, one model per
                                                                                       language (wasmtime, CPU)
                                          audit: sizes, length, language only    <--  text
       <- { text, language, ... }
Text goes into the message box
"Heard by voice. Check the text..."
Send   -> POST /chat (unchanged)
Answer -> read aloud with an on-device browser voice (optional)
```

| Part | Where | Notes |
|---|---|---|
| Transcriber | `backend/app/speech/transcription.py`, `tinyasr.py` | `TinyAsrTranscriber` (TinyASR models, run by wasmtime 51.0.0 on the CPU) or `DisabledTranscriber`. The engine and each language are loaded on first use; one transcription runs at a time |
| Service | `backend/app/services/speech_service.py` | Checks, rate limit, audit, error codes |
| API | `GET /api/v1/chat/speech`, `POST /api/v1/chat/transcriptions` | Any role with `chat:use` |
| Settings | `SPEECH_ENGINE`, `SPEECH_MODEL_DIR`, `SPEECH_MAX_AUDIO_BYTES` (4 MiB), `SPEECH_MAX_SECONDS` (60), `SPEECH_RATE_LIMIT_PER_MINUTE` (10) | `backend/.env.example` |
| Frontend | `frontend/src/features/chat/voice.ts`, `pages/ChatPage.tsx` | Speak / Stop / Cancel, timer, "check the text" note, Read aloud per answer, "Read answers aloud" toggle |

**Languages.** People can speak English, Hindi or Telugu whatever the chat's language box says. A small detector
(`tinylid`) listens first and its language is used when it is at least 60% sure, the value TinyASR's own guide uses.
Otherwise the chat's language is used and, if that gives no words, the language the detector heard. For English, the model is
given a short list of plan words (copay, coinsurance, deductible, prior authorization, ...) to listen for; without it,
"copay" was heard as "copy". The list names no member, claim or amount, and is not used for Hindi or Telugu.

## 2. Privacy and safety decisions

| Decision | Why |
|---|---|
| Speech to text runs on the IHSA server with a local model | The project's rule: no patient information goes to an external service without an approved privacy and security design. A spoken question can contain a member's details |
| Audio is decoded in memory and never stored; the text is neither logged nor audited | Only the person needs it. The audit event `CHAT_AUDIO_TRANSCRIBED` keeps format, size, length, language, engine and time |
| The text is put in the message box, **not sent automatically** | Speech recognition mishears names, numbers and IDs (see §4: every spoken claim number was wrong). The person checks it first; the sent message then goes through the usual masking and audit |
| The file type is checked from its bytes, not its name or declared type | Same rule as document uploads |
| Size is limited before the body is read (middleware) and again in the route; length is limited after decoding | A long or large upload can't tie up the CPU |
| Per-user rate limit (10 a minute) | Transcription is CPU-heavy |
| Read-aloud uses only voices that run on the device (`localService`) | Some browsers offer online voices that send the text to a cloud service. Answers can contain a member's details, so those voices are never used. If a browser has no on-device voice for the chat language, the read-aloud buttons are not shown |
| The microphone is released as soon as recording stops | The browser's recording indicator goes off |
| Without the model (or with `SPEECH_ENGINE=disabled`) the API reports voice as unavailable and the Speak button is hidden | Typing always works |

## 3. Tests

| Check | Result |
|---|---|
| Unit tests (`tests/unit/test_speech.py`): format detection from bytes, language choice, empty / unreadable / too-long audio, missing model, settings | 17 passed |
| API tests (`tests/api/test_ihsa2_phase12_voice.py`, stand-in transcriber): sign-in required, status, transcription and audit without the words, nothing sent to chat, all roles, language passed through, unknown language, non-audio, too large, unreadable, unavailable, rate limit | 12 passed |
| Frontend tests (`src/features/chat/voice.test.tsx`): error wording, on-device voices only, record → text in box → nothing sent until Send, chat language sent with the recording, blocked microphone, server unavailable, Speak hidden without a model or without browser support, read-aloud on and off | 10 passed |
| Real model through the API | Two synthesized English questions transcribed correctly; sent to `/chat`, they were answered from the member's plan record ($40 specialist copay) and claims |
| Real browser (Chromium, desktop app browser pane) | A synthesized clip was fed in as the microphone. The page's own recorder produced WebM/Opus, the server transcribed it, and the text appeared with the check note; nothing was sent until Send. No console errors. Layout checked at 375 px |

The browser check could not use a real person speaking into a real microphone.

## 4. English smoke measurement

`backend/scripts/voice_smoke.py` speaks the 12 questions in `backend/data/evaluation/voice/questions_en.json` with
each offline Windows voice (David, Hazel, Zira: 36 clips), transcribes them with the configured model and scores
words after lower-casing and removing punctuation. The questions were written before the first run, and nothing
was changed after seeing the results. Results: `backend/data/evaluation/results/voice_smoke.json`.

| Metric (36 clips, 2026-12-18) | Result |
|---|---|
| Word error rate | 6.2% |
| Clips with every word right | 31/36 |
| Time per clip, p50 / max (model already loaded) | 2.66 s / 2.84 s |
| Processing time ÷ audio length, p50 | 0.81 |
| First request after start (loads the model) | about 4–7 s |

What went wrong:

- **Claim numbers:** "SYN CLM 2026 000101" was wrong in all three voices (for example "CLM 2020-600-00101").
  IDs should be typed, or at least checked; the screen says so after every voice input.
- "MRI" was heard as "MI" once (Hazel).
- "coinsurance" was written "co-insurance" once. This counts as an error here only because of how words are
  split; the meaning is right.

**What this does not show.** These are clean synthesized voices with no background noise, a quiet channel and no
accent variety. Real people, phone microphones and noisy rooms will do worse. **Hindi and Telugu were not
measured**: this laptop has no offline Hindi or Telugu voice to make test clips with. Whisper's published accuracy
for Telugu is much lower than for English, so Telugu voice input should be treated as experimental.

## 5. Running it

```powershell
cd backend
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m scripts.download_speech_model
```

The files are about 111 MB and are downloaded once; they are not in the repository or the Docker image. Each file is
checked against a fixed SHA-256 when it is downloaded and again when it is loaded. In Docker, put them in the
`models` volume at `/data/models/tinyasr`. Without them, voice input is simply hidden.

## 6. Limits

- Not tested with real people or real microphones; no usability study.
- Hindi and Telugu were measured on only 20 clips each of people reading news-like sentences, not health plan questions.
- CPU only. About 0.2 × the clip length on this laptop, one request at a time; a busy server would need a queue
  or a GPU.
- Recording needs a secure page (HTTPS or localhost) and a browser with `MediaRecorder` (current Chrome, Edge,
  Firefox and Safari have it).
- Read-aloud depends on the voices installed on the person's device. Many devices have no on-device Telugu or
  Hindi voice, so the read-aloud buttons are not shown for those languages there.
- Voice is a different way to type. It adds no new assistant abilities and does not make the assistant suitable
  for medical advice or decisions.

## 7. Environment

One laptop (Intel Core i5-1335U, 16 GB RAM, Windows 11), Python 3.12.0, faster-whisper 1.2.1, CTranslate2 4.9.3,
PyAV 15.1.0, model `Systran/faster-whisper-small` (int8, CPU), PostgreSQL 18.0 on localhost.

## 8. The change to TinyASR (2027-01-02)

[TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) is a set of small speech models published by Telegram
(Apache-2.0). Each model file covers a few languages and is 30 to 38 MiB.

**What is installed.** Three model files (English, Hindi, Telugu), a language detector, a speech finder and the
engine: 111 MB, against 464 MB for Whisper small. With all three languages loaded the engine uses about 200 MB of
memory. The `tinyasr` package on PyPI is not used: it is made by someone else, under GPL-3.0. IHSA runs the engine
project's own WebAssembly build with `wasmtime` (Apache-2.0). WebAssembly code can't open files or use the network.

**Accuracy on the same clips.** Word error rate: wrong, missing and extra words per 100 spoken words. Lower is better.

| Clips | Whisper small (old) | TinyASR (new) |
|---|---|---|
| 12 health plan questions × 3 Windows voices, English (36 clips) | 6.2% | **5.2%** |
| People reading, English (20 clips) | 8.6% | **7.0%** |
| People reading, Hindi (first 8 clips) | 55.8% | **8.2%** |
| People reading, Telugu (first 3 clips) | 100% | **12.8%** |

TinyASR was also run on all 20 clips of Hindi (10.1%) and Telugu (17.5%). Whisper was stopped early on these two
because it took about 10 seconds per Hindi clip and over 90 seconds per Telugu clip, so its numbers there rest on
very few clips. The human clips are the first ones in the test part of Google's public FLEURS set. Nothing was tuned
on any of these clips. The English word list was compared with no list: it helps with plan questions (8.2% to 5.2%)
and costs a little on general speech (6.6% to 7.0%). It was kept, because plan questions are what the assistant hears.

**Speed**, both on the same 8 English questions, laptop on battery: 0.81 s per question (middle value) against
5.62 s. `scripts/voice_smoke.py` in the same state: 0.6 s middle, 1.5 s longest
(`backend/data/evaluation/results/voice_smoke_tinyasr.json`). A 59-second recording took about 15 s on battery.

**Language detector:** right on 59 of the 60 human clips (one Telugu clip was taken for Hindi) and all 36 question
clips. Cut to 4 seconds it was right on 58 of 60, cut to 2 seconds on 53 of 60. Every mistake was less than 60% sure.
Indian-accented English was not measured.

**Still wrong:** claim numbers. "SYN CLM 2026 000101" came out as "in CLM2026000101": the digits were right in all
three voices, but the letters "SYN" were not. "MRI" was heard as "MI" once. People still check the text before
sending.

**Not tested:** real people speaking into a real microphone, noisy rooms, and health plan questions in Hindi or
Telugu.
