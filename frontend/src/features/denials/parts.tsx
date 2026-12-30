// Small pieces the denial pages share.
import { useState, type ReactNode } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Alert, Button, ErrorState } from "../../components/ui";
import { describeError, isApiError } from "../../lib/errors";
import type { Language, RequestedReason } from "../../types/api";
import { ANSWER_LANGUAGES } from "../chat/chat-i18n";
import { DENIAL_TEXT, ERROR_TEXT } from "./denial-i18n";
import { setDenialLanguage, useDenialLanguage } from "./denial-language";
import { SUPPORT_REASONS } from "./denial-text";

/** The one language choice of the denial pages: labels, the explanation and new answers follow it. */
export function DenialLanguage() {
  const lang = useDenialLanguage();
  return (
    <div className="row denial-language" role="group" aria-label={DENIAL_TEXT[lang].language}>
      {ANSWER_LANGUAGES.map((l) => (
        <button key={l.code} type="button" lang={l.code} className="chip" aria-pressed={lang === l.code} onClick={() => setDenialLanguage(l.code)}>
          {l.name}
        </button>
      ))}
    </div>
  );
}

/** Says that the labels were not checked by a translator. Nothing to say in English. */
export function TranslationNote() {
  const note = DENIAL_TEXT[useDenialLanguage()].translationNote;
  return note ? <p className="muted small">{note}</p> : null;
}

/** ErrorState in the chosen language. */
export function DenialError({ error, onRetry, lang }: { error: unknown; onRetry?: () => void; lang: Language }) {
  if (lang === "en") return <ErrorState error={error} onRetry={onRetry} />;
  const texts = ERROR_TEXT[lang];
  const known = isApiError(error) ? (texts[error.code] ?? texts[error.kind] ?? texts[String(error.status)]) : undefined;
  const { title, message } = known ?? texts.other!;
  return (
    <Alert tone="danger" title={title}>
      <p>{message}</p>
      {onRetry && describeError(error).retryable && <Button variant="secondary" onClick={onRetry}>{texts.retry!.title}</Button>}
    </Alert>
  );
}

export interface SupportDraft { reason: RequestedReason; note?: string; share: boolean }

/** Asks for a person. Render it with a new `key` for each request so it starts from that request's reason. */
export function SupportDialog({ lang, initial, canShare = false, busy, onSend, onCancel, children }: {
  lang: Language; initial: RequestedReason; canShare?: boolean; busy: boolean; onSend: (d: SupportDraft) => void; onCancel: () => void; children?: ReactNode;
}) {
  const t = DENIAL_TEXT[lang];
  const [reason, setReason] = useState(initial);
  const [note, setNote] = useState("");
  const [share, setShare] = useState(true);
  const reasons: RequestedReason[] = SUPPORT_REASONS.some((r) => r === initial) ? [...SUPPORT_REASONS] : [initial, ...SUPPORT_REASONS];
  return (
    <ConfirmDialog open title={t.supportTitle} confirmLabel={t.supportSend} cancelLabel={t.cancel} busy={busy} onCancel={onCancel}
      onConfirm={() => onSend({ reason, share: canShare && share, ...(note.trim() ? { note: note.trim() } : {}) })}>
      <p>{t.supportText}</p>
      {children}
      <div className="field">
        <label htmlFor="support-reason">{t.supportWhy}</label>
        <select id="support-reason" value={reason} onChange={(e) => setReason(e.target.value as RequestedReason)}>
          {reasons.map((r) => <option key={r} value={r}>{t.supportReason[r]}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="support-note">{t.supportNote}</label>
        <textarea id="support-note" rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      {canShare && <label className="row"><input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} /> {t.supportShare}</label>}
    </ConfirmDialog>
  );
}
