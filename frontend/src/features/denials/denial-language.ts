// The language of the denial pages: one choice for all of them, kept for this browser tab only. It is a preference,
// so nothing about the person or their notices is stored.
import { useSyncExternalStore } from "react";

import type { Language } from "../../types/api";

const KEY = "ihsa.explanation-language";
const listeners = new Set<() => void>();

/** The language this person chose, or null when they haven't. */
export function chosenLanguage(): Language | null {
  const saved = sessionStorage.getItem(KEY);
  return saved === "en" || saved === "te" || saved === "hi" ? saved : null;
}

export function setDenialLanguage(language: Language): void {
  sessionStorage.setItem(KEY, language);
  listeners.forEach((l) => l());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export function useDenialLanguage(): Language {
  return useSyncExternalStore(subscribe, chosenLanguage) ?? "en";
}
