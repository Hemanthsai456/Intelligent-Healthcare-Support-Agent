// The explanation of one denial notice: seven parts, the sources behind every sentence, questions, and a way to reach
// a person. All facts and checks come from the backend; this file only lays them out. Text is always shown as text.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { MetaBadge } from "../../components/status";
import { Alert, Button, ErrorState, LoadingState } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { isApiError } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import { DownloadButton } from "../../pages/DocumentsPage";
import { denialsService, documentsService } from "../../services";
import type { DenialExplanation as Explanation, ExplanationSentence, ExplanationSource, Language, NoticeAnswer, RequestedReason } from "../../types/api";
import { ANSWER_LANGUAGES } from "../chat/chat-i18n";
import { EXPLANATION_TEXT, reviewMeta, statusMeta } from "./explanation-i18n";

/** The quoted words marked on their page. Line breaks differ between a quote and its page, so any space matches any other. */
function Marked({ text, quote, missing, label }: { text: string; quote: string; missing: string; label: string }) {
  // The box scrolls, so it can be focused and moved through with the keyboard.
  const ref = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const mark = ref.current?.querySelector("mark");
    if (ref.current && mark) ref.current.scrollTop = mark.offsetTop - ref.current.clientHeight / 2;
  }, [text, quote]);
  const box = { ref, className: "source-page", role: "region", "aria-label": label, tabIndex: 0 };
  const words = quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const found = new RegExp(words.join("\\s+")).exec(text);
  if (!found) return <><p className="muted small">{missing}</p><pre {...box}>{text}</pre></>;
  const end = found.index + found[0].length;
  return <pre {...box}>{text.slice(0, found.index)}<mark>{found[0]}</mark>{text.slice(end)}</pre>;
}

function PageText({ source, lang }: { source: ExplanationSource; lang: Language }) {
  const t = EXPLANATION_TEXT[lang];
  const [open, setOpen] = useState(false);
  const req = useRequest((signal) => documentsService.text(source.document_id!, signal));
  const toggle = () => {
    setOpen(!open);
    if (!open && req.state.status !== "success") void req.run();
  };
  const page = req.state.status === "success" ? req.state.data.pages.find((p) => p.page_number === source.page_number) : undefined;
  return (
    <>
      <div className="row">
        <button type="button" className="link-button small" aria-expanded={open} onClick={toggle}>{open ? t.hidePage : t.showPage}</button>
        <DownloadButton documentId={source.document_id!} />
      </div>
      {open && req.state.status === "loading" && <LoadingState label={t.pageLoading} />}
      {open && req.state.status === "error" && <ErrorState error={req.state.error} onRetry={() => void req.run()} />}
      {open && req.state.status === "success" && (page?.text ? <Marked text={page.text} quote={source.supporting_text} missing={t.notOnPage} label={`${source.title}, ${t.page(source.page_number!)}`} /> : <p className="muted small">{t.pageUnreadable}</p>)}
    </>
  );
}

function where(s: ExplanationSource, lang: Language): string {
  const t = EXPLANATION_TEXT[lang];
  if (s.traceability === "RECORD") return t.fromRecord;
  return [s.version && `${t.version} ${s.version}`, s.page_number ? t.page(s.page_number) : t.noPages, s.section && `${t.section}: ${s.section}`].filter(Boolean).join(" · ");
}

function Sources({ items, lang, prefix }: { items: ExplanationSource[]; lang: Language; prefix: string }) {
  return (
    <ul className="plain-list explain-sources">
      {items.map((s, i) => (
        <li key={s.source_id}>
          <details id={`${prefix}-${s.source_id}`}>
            <summary><strong>[{i + 1}]</strong> {s.title} <span className="muted small">· {where(s, lang)}</span></summary>
            <blockquote lang="en">{s.supporting_text}</blockquote>
            {s.opens_in === "UPLOADED_DOCUMENT" && s.document_id && <PageText source={s} lang={lang} />}
          </details>
        </li>
      ))}
    </ul>
  );
}

function Sentences({ items, sources, lang, onSource, showBasis = true }: {
  items: ExplanationSentence[]; sources: ExplanationSource[]; lang: Language; onSource: (id: string) => void; showBasis?: boolean;
}) {
  const t = EXPLANATION_TEXT[lang];
  return (
    <ul className="plain-list explain-sentences">
      {items.map((s) => (
        <li key={s.sentence_id}>
          <span>{s.text}</span>{" "}
          {s.source_ids.map((id) => {
            const n = sources.findIndex((x) => x.source_id === id) + 1;
            const source = sources[n - 1];
            return source && (
              <button key={id} type="button" className="source-ref" aria-label={`${t.sources} ${n}: ${source.title}, ${where(source, lang)}`} onClick={() => onSource(id)}>{n}</button>
            );
          })}
          {s.original_text && <blockquote lang="en" aria-label={t.original}>{s.original_text}</blockquote>}
          {showBasis && s.basis !== "GUIDANCE" && <span className={`basis basis-${s.basis.toLowerCase()}`}>{t.basis[s.basis]}</span>}
        </li>
      ))}
    </ul>
  );
}

/** Sentences with their numbered sources underneath; a number opens its source and moves there. */
function WithSources({ sources, lang, label, children }: { sources: ExplanationSource[]; lang: Language; label: ReactNode; children: (open: (id: string) => void) => ReactNode }) {
  const prefix = useId();
  const [shown, setShown] = useState(false);
  const [jump, setJump] = useState<{ id: string } | null>(null); // a new object each time, so a second click works too
  useEffect(() => {
    const el = jump && (document.getElementById(`${prefix}-${jump.id}`) as HTMLDetailsElement | null);
    if (!el) return;
    el.open = true;
    el.scrollIntoView?.({ block: "nearest" });
    el.querySelector("summary")?.focus();
  }, [jump, prefix]);
  const open = (id: string) => {
    setShown(true);
    setJump({ id });
  };
  return (
    <>
      {children(open)}
      {sources.length > 0 && (
        <details className="section" open={shown} onToggle={(e) => e.target === e.currentTarget && setShown(e.currentTarget.open)}>
          <summary>{label}</summary>
          <Sources items={sources} lang={lang} prefix={prefix} />
        </details>
      )}
    </>
  );
}

function Answer({ item, onPerson }: { item: NoticeAnswer; onPerson?: (reason: RequestedReason) => void }) {
  const t = EXPLANATION_TEXT[item.language];
  return (
    <li>
      <p className="notice-question"><span className="sr-only">{t.you}: </span>{item.question}</p>
      <div className="notice-answer" lang={item.language} aria-label={t.answer} role="group">
        <WithSources sources={item.sources} lang={item.language} label={t.sourceCount(item.sources.length)}>
          {(open) => <Sentences items={item.sentences} sources={item.sources} lang={item.language} onSource={open} />}
        </WithSources>
        {item.escalation_reason && onPerson && <Button variant="secondary" className="btn-sm" onClick={() => onPerson(item.escalation_reason!)}>{t.person}</Button>}
      </div>
    </li>
  );
}

function Questions({ id, lang, suggested, onPerson }: { id: string; lang: Language; suggested: string[]; onPerson?: (reason: RequestedReason) => void }) {
  const t = EXPLANATION_TEXT[lang];
  const history = useRequest((signal) => denialsService.questions(id, signal));
  const [items, setItems] = useState<NoticeAnswer[]>([]);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const retry = useRef<{ message: string; key: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    void history.run().then((r) => r && setItems(r.items));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per notice
  }, [id]);

  const ask = async (question: string) => {
    const message = question.trim();
    if (!message || pending) return;
    // The same question sent again after a failure keeps its id, so it is never answered twice.
    const key = retry.current?.message === message ? retry.current.key : crypto.randomUUID();
    retry.current = { message, key };
    setPending(message);
    setError(null);
    try {
      const reply = await denialsService.ask(id, message, lang, key);
      retry.current = null;
      setItems((old) => [...old, reply]);
      setText("");
      requestAnimationFrame(() => end.current?.scrollIntoView?.({ block: "nearest" }));
    } catch (e) {
      setText(message);
      setError(e);
    } finally {
      setPending(null);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const last = items[items.length - 1];
  const options = last && last.language === lang ? last.suggested_questions : suggested;
  return (
    <section className="denial-group notice-questions" aria-label={t.askTitle}>
      <h3>{t.askTitle}</h3>
      {history.state.status === "error" && <ErrorState error={history.state.error} onRetry={() => void history.run().then((r) => r && setItems(r.items))} />}
      {items.length === 0 && !pending && <p className="muted small">{t.noQuestions}</p>}
      <ol className="plain-list" aria-live="polite">
        {items.map((a) => <Answer key={a.message_id} item={a} onPerson={onPerson} />)}
        {pending && <li><p className="notice-question">{pending}</p><LoadingState label={t.thinking} /></li>}
      </ol>
      <div ref={end} />
      <div className="row">
        {options.map((q) => <button key={q} type="button" className="chip" disabled={Boolean(pending)} onClick={() => void ask(q)}>{q}</button>)}
      </div>
      {Boolean(error) && <ErrorState error={error} />}
      <form className="notice-ask" onSubmit={submit}>
        <label htmlFor="notice-question" className="small">{t.askLabel}</label>
        <div className="row">
          <input id="notice-question" type="text" maxLength={500} placeholder={t.askHint} value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" busy={Boolean(pending)} disabled={!text.trim()}>{t.send}</Button>
        </div>
      </form>
    </section>
  );
}

const LANGUAGE_KEY = "ihsa.explanation-language";

function chosenLanguage(): Language | null {
  const saved = sessionStorage.getItem(LANGUAGE_KEY);
  return saved === "en" || saved === "te" || saved === "hi" ? saved : null;
}

export function DenialExplanation({ denialId, readOnly = false, onEscalated }: { denialId: string; readOnly?: boolean; onEscalated?: () => void }) {
  const [lang, setLang] = useState<Language>("en");
  const [data, setData] = useState<Explanation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [dialog, setDialog] = useState<RequestedReason | null>(null);
  const [note, setNote] = useState("");
  const [share, setShare] = useState(true);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const stored = useRequest(async (signal) => {
    // The language this person chose last. A support agent can't change it, so English comes first for them.
    const wanted = readOnly ? "en" : chosenLanguage();
    if (!wanted) return denialsService.explanation(denialId, signal);
    try {
      return await denialsService.explanation(denialId, signal, wanted);
    } catch (e) {
      if (isApiError(e) && e.code === "EXPLANATION_NOT_PREPARED") return denialsService.explanation(denialId, signal);
      throw e;
    }
  });
  const load = () => void stored.run().then((r) => {
    if (!r) return;
    setData(r);
    setLang(r.language);
  });
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per notice
  }, [denialId]);

  const t = EXPLANATION_TEXT[lang];
  const write = async (language: Language) => {
    setBusy(true);
    setError(null);
    setLang(language);
    try {
      setData(await denialsService.explain(denialId, language));
      sessionStorage.setItem(LANGUAGE_KEY, language);
    } catch (e) {
      setError(e);
      if (data) setLang(data.language); // what is on screen stays in the language it is written in
    } finally {
      setBusy(false);
    }
  };
  const send = async () => {
    setSending(true);
    setError(null);
    try {
      const r = await denialsService.escalate(denialId, { reason: dialog ?? "PERSON_REQUESTED", include_conversation: share, ...(note.trim() ? { note: note.trim() } : {}) });
      setSent(r.already_open ? t.personAlready(r.case.case_number) : t.personOpen(r.case.case_number));
      setData((d) => d && { ...d, human_review: "REQUESTED", escalation: { ...d.escalation, support_case: r.case } });
      onEscalated?.();
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
      setDialog(null);
    }
  };

  const none = stored.state.status === "error" && isApiError(stored.state.error) && stored.state.error.code === "EXPLANATION_NOT_PREPARED";
  if (!data && !busy && stored.state.status === "error" && !none) return <ErrorState error={stored.state.error} onRetry={load} />;
  if (!data && !busy && stored.state.status !== "error") return <LoadingState label="Loading…" />;
  if (!data && readOnly) return null;
  const v = data?.validation;
  const why = data?.sections.find((s) => s.key === "why")?.sentences.filter((s) => s.original_text && (s.basis === "NOTICE" || s.basis === "NEEDS_VERIFICATION" || s.basis === "INFERRED") && data.sources.some((x) => s.source_ids.includes(x.source_id) && x.kind === "DENIAL_NOTICE"));
  return (
    <section className="denial-explanation" aria-label={t.title} aria-busy={busy} lang={lang}>
      <div className="card-head">
        <div>
          <h2>{t.title}</h2>
          <p className="muted small">{t.intro}</p>
        </div>
        {!readOnly && (
          <div className="row" role="group" aria-label={t.language}>
            {ANSWER_LANGUAGES.map((l) => (
              <button key={l.code} type="button" lang={l.code} className="chip" aria-pressed={lang === l.code} disabled={busy} onClick={() => (data ? l.code !== lang && void write(l.code) : setLang(l.code))}>{l.name}</button>
            ))}
          </div>
        )}
      </div>
      {!data && !busy && <Button onClick={() => void write(lang)}>{t.explain}</Button>}
      {busy && <LoadingState label={t.writing} />}
      {Boolean(error) && <ErrorState error={error} />}
      {sent && <Alert tone="success"><span>{sent}</span> <Link to="/cases">→</Link></Alert>}
      {data && (
        <div className={busy ? "is-stale" : undefined}>
          {!data.is_current && !readOnly && (
            <Alert tone="warning">
              <p>{t.changed}</p>
              <Button variant="secondary" busy={busy} onClick={() => void write(lang)}>{t.update}</Button>
            </Alert>
          )}
          <div className="row"><MetaBadge meta={statusMeta(data.status, lang)} /> <MetaBadge meta={reviewMeta(data.human_review, lang)} /></div>
          <WithSources key={data.explanation_id} sources={data.sources} lang={lang} label={<h3 className="inline-heading">{t.sourceCount(data.sources.length)}</h3>}>
            {(open) => (
              <>
                <div className="explain-summary">
                  <h3>{t.shortly}</h3>
                  <Sentences items={data.summary} sources={data.sources} lang={lang} onSource={open} showBasis={false} />
                  {why && why.length > 0 && (
                    <>
                      <p className="small muted">{t.reason}</p>
                      {[...new Set(why.map((s) => s.original_text!))].map((q) => <blockquote key={q} lang="en">{q}</blockquote>)}
                    </>
                  )}
                </div>
                {data.records_withheld && <p className="muted small">Statements that use the member's own plan records are left out here, because this case doesn't give access to those records.</p>}
                <div className="denial-groups">
                  {data.sections.filter((s) => s.sentences.length > 0).map((s) => (
                    <section key={s.key} className="denial-group" aria-label={s.title}>
                      <h3>{s.title}</h3>
                      <Sentences items={s.sentences} sources={data.sources} lang={lang} onSource={open} />
                    </section>
                  ))}
                </div>
              </>
            )}
          </WithSources>
          {v && (
            <details className="section small">
              <summary>{t.checks}</summary>
              <p>{t.checked(v.sentences_checked, v.sources.in_file + v.sources.in_stored_text, v.sources.from_records)}</p>
              {v.status !== "PASSED" && <p>{t.removed}</p>}
              {data.generation_method === "LANGUAGE_MODEL_REWORDED" && <p>{t.model}</p>}
              {data.generation_method === "FIXED_TEXT_MODEL_UNAVAILABLE" && <p>{t.modelDown}</p>}
              <p className="muted">{formatDateTime(data.created_at)}</p>
            </details>
          )}
          {!readOnly && <Questions id={denialId} lang={lang} suggested={data.suggested_questions} onPerson={data.escalation.support_case ? undefined : setDialog} />}
          {!readOnly && !data.escalation.support_case && (
            <Button variant={data.escalation.recommended ? "primary" : "secondary"} onClick={() => setDialog("PERSON_REQUESTED")}>{t.person}</Button>
          )}
        </div>
      )}
      <ConfirmDialog open={dialog !== null} title={t.personTitle} confirmLabel={t.personSend} busy={sending} onCancel={() => setDialog(null)} onConfirm={() => void send()}>
        <p>{t.personText}</p>
        <div className="field">
          <label htmlFor="escalate-note">{t.personNote}</label>
          <textarea id="escalate-note" rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <label className="row"><input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} /> {t.personShare}</label>
      </ConfirmDialog>
    </section>
  );
}
