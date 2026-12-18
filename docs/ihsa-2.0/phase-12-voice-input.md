# IHSA 2.0 Phase 12: voice input and read-aloud for the assistant

**Date:** 2026-12-18 · **Scope:** speech to text for chat questions, answers read aloud · **Data:** synthetic only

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
                                          decode in memory (PyAV), length limit  -->  faster-whisper "small"
                                                                                       (CTranslate2, CPU, int8)
                                          audit: sizes, length, language only    <--  text
       <- { text, language, ... }
Text goes into the message box
"Heard by voice. Check the text..."
Send   -> POST /chat (unchanged)
Answer -> read aloud with an on-device browser voice (optional)
```

| Part | Where | Notes |
|---|---|---|
| Transcriber | `backend/app/speech/transcription.py` | `LocalWhisperTranscriber` (faster-whisper 1.2.1, model `Systran/faster-whisper-small`, CPU, int8) or `DisabledTranscriber`. The model is loaded on first use; one transcription runs at a time |
| Service | `backend/app/services/speech_service.py` | Checks, rate limit, audit, error codes |
| API | `GET /api/v1/chat/speech`, `POST /api/v1/chat/transcriptions` | Any role with `chat:use` |
| Settings | `SPEECH_ENGINE`, `SPEECH_MODEL_DIR`, `SPEECH_COMPUTE_TYPE`, `SPEECH_CPU_THREADS`, `SPEECH_MAX_AUDIO_BYTES` (4 MiB), `SPEECH_MAX_SECONDS` (60), `SPEECH_RATE_LIMIT_PER_MINUTE` (10) | `backend/.env.example` |
| Frontend | `frontend/src/features/chat/voice.ts`, `pages/ChatPage.tsx` | Speak / Stop / Cancel, timer, "check the text" note, Read aloud per answer, "Read answers aloud" toggle |

**Languages.** The browser sends the chat's selected language (English, Hindi or Telugu), so the model does not
have to guess it (guessing costs a second pass of about 2.4 s). If no language is given, the model's guess is
limited to those three. For English, the model is given a short list of plan words (copay, coinsurance,
deductible, prior authorization, ...) as context; without it, "copay" was heard as "copy". The hint names no
member, claim or amount, and is not used for Hindi or Telugu, where an English hint could pull the text towards
English.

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
.\.venv\Scripts\python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir='.local/models/faster-whisper-small')"
```

The model is about 464 MB and is downloaded once; it is not in the repository or the Docker image. In Docker,
put it in the `models` volume at `/data/models/faster-whisper-small`. Without it, voice input is simply hidden.

`av` is pinned to 15.1.0 because faster-whisper 1.2.1 passes an argument that PyAV 17 and later removed.

## 6. Limits

- Not tested with real people or real microphones; no usability study.
- Hindi and Telugu speech recognition not measured; Telugu accuracy is expected to be weak.
- CPU only. About 0.8 × the clip length on this laptop, one request at a time; a busy server would need a queue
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
