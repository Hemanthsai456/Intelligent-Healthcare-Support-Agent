/**
 * IHSA 2.0 Phase 12: voice for the assistant.
 *
 * Speaking: the browser records a short clip (MediaRecorder) and the backend turns it into text with a local
 * model. The text is put in the message box for the person to check and edit; nothing is sent until they press
 * Send, because speech recognition can mishear names, numbers and IDs.
 *
 * Listening: answers are read aloud with the browser's speech synthesis, using only voices that run on this
 * device (`localService`). Some browsers offer online voices that send the text to a cloud service; answers can
 * contain a member's details, so those voices are never used.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { chatService } from "../../services";
import { ApiError } from "../../lib/errors";
import type { Language } from "../../types/api";

const RECORDER_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"];
const BCP47: Record<Language, string> = { en: "en", hi: "hi", te: "te" };

export function canRecord(): boolean {
  return typeof window !== "undefined" && typeof window.MediaRecorder !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
}

export function recorderType(): string | undefined {
  if (typeof window === "undefined" || typeof window.MediaRecorder === "undefined") return undefined;
  return RECORDER_TYPES.find((t) => window.MediaRecorder.isTypeSupported?.(t));
}

export type VoiceError = "denied" | "no_mic" | "too_short" | "not_understood" | "unavailable" | "failed" | "rate_limited";
export type VoiceState = "idle" | "starting" | "recording" | "transcribing";

export function voiceErrorFrom(err: unknown): VoiceError {
  if (err instanceof DOMException) {
    if (err.name === "NotAllowedError" || err.name === "SecurityError") return "denied";
    if (err.name === "NotFoundError" || err.name === "NotReadableError") return "no_mic";
  }
  if (err instanceof ApiError) {
    if (err.code === "SPEECH_UNAVAILABLE") return "unavailable";
    if (err.status === 429) return "rate_limited";
    if (err.code === "UNREADABLE_AUDIO" && err.details.some((d) => d.issue === "EMPTY_AUDIO")) return "too_short";
  }
  return "failed";
}

/** Record, stop, transcribe. `onText` receives what was heard (possibly empty). */
export function useVoiceInput({ language, maxSeconds, onText }: { language: Language; maxSeconds: number; onText: (text: string) => void }) {
  const [state, setState] = useState<VoiceState>("idle");
  const [error, setError] = useState<VoiceError | null>(null);
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<number | null>(null);
  const cancelled = useRef(false);
  const abort = useRef<AbortController | null>(null);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  const release = useCallback(() => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
    stream.current?.getTracks().forEach((t) => t.stop()); // turns the browser's microphone indicator off
    stream.current = null;
    recorder.current = null;
  }, []);

  const stop = useCallback(() => {
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
  }, []);

  const cancel = useCallback(() => {
    cancelled.current = true;
    abort.current?.abort();
    stop();
    release();
    setState("idle");
  }, [release, stop]);

  const start = useCallback(async () => {
    setError(null);
    cancelled.current = false;
    setState("starting");
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      stream.current = media;
      const type = recorderType();
      const rec = new MediaRecorder(media, type ? { mimeType: type } : undefined);
      chunks.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.current.push(e.data);
      };
      rec.onstop = async () => {
        const blob = new Blob(chunks.current, { type: rec.mimeType || type || "audio/webm" });
        chunks.current = [];
        release();
        if (cancelled.current) return;
        if (blob.size === 0) {
          setError("too_short");
          setState("idle");
          return;
        }
        setState("transcribing");
        abort.current = new AbortController();
        try {
          const result = await chatService.transcribe(blob, language, abort.current.signal);
          if (!cancelled.current) {
            if (result.text.trim()) onTextRef.current(result.text.trim());
            else setError("not_understood");
          }
        } catch (err) {
          if (!cancelled.current) setError(voiceErrorFrom(err));
        } finally {
          abort.current = null;
          setState("idle");
        }
      };
      recorder.current = rec;
      rec.start();
      setSeconds(0);
      setState("recording");
      const started = Date.now();
      timer.current = window.setInterval(() => {
        const s = Math.floor((Date.now() - started) / 1000);
        setSeconds(s);
        if (s >= maxSeconds) rec.stop(); // the server refuses longer clips anyway
      }, 250);
    } catch (err) {
      release();
      setError(voiceErrorFrom(err));
      setState("idle");
    }
  }, [language, maxSeconds, release]);

  useEffect(() => () => {
    cancelled.current = true;
    abort.current?.abort();
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    release();
  }, [release]);

  return { state, error, seconds, start, stop, cancel, clearError: () => setError(null) };
}

/** On-device voices for a language, best match first. Online (cloud) voices are left out on purpose. */
export function localVoices(language: Language): SpeechSynthesisVoice[] {
  if (typeof window === "undefined" || !window.speechSynthesis) return [];
  const code = BCP47[language];
  return window.speechSynthesis
    .getVoices()
    .filter((v) => v.localService && v.lang.toLowerCase().split(/[-_]/)[0] === code)
    .sort((a, b) => Number(b.default) - Number(a.default));
}

/** Read answers aloud. `speakingId` says which answer is being read, so its button can say "Stop". */
export function useSpeaker(language: Language) {
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(() => localVoices(language)[0] ?? null);
  const [speakingId, setSpeakingId] = useState<string | null>(null);

  useEffect(() => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    if (!synth) return;
    const update = () => setVoice(localVoices(language)[0] ?? null);
    update();
    synth.addEventListener?.("voiceschanged", update); // Chrome loads its voice list after the page
    return () => synth.removeEventListener?.("voiceschanged", update);
  }, [language]);

  const stop = useCallback(() => {
    window.speechSynthesis?.cancel();
    setSpeakingId(null);
  }, []);

  const speak = useCallback(
    (id: string, text: string) => {
      if (!voice || !window.speechSynthesis) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.voice = voice;
      u.lang = voice.lang;
      u.onend = () => setSpeakingId((cur) => (cur === id ? null : cur));
      u.onerror = u.onend;
      setSpeakingId(id);
      window.speechSynthesis.speak(u);
    },
    [voice],
  );

  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  return { available: voice !== null, speakingId, speak, stop };
}

const SPEAK_KEY = "ihsa.speakAnswers";
export function loadSpeakAnswers(): boolean {
  try {
    return window.localStorage.getItem(SPEAK_KEY) === "1";
  } catch {
    return false;
  }
}
export function saveSpeakAnswers(on: boolean): void {
  try {
    window.localStorage.setItem(SPEAK_KEY, on ? "1" : "0");
  } catch {
    /* storage may be blocked; the toggle still works for this page */
  }
}
