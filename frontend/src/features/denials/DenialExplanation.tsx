// The explanation of one denial notice: seven parts, the sources behind every sentence, questions, and a way to reach
// a person. All facts and checks come from the backend; this file only lays them out. Text is always shown as text.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { MetaBadge } from "../../components/status";
import { Alert, Button, LoadingState } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { isApiError } from "../../lib/errors";
import { formatDate, formatDateTime } from "../../lib/format";
import { DownloadButton } from "../../pages/DocumentsPage";
import { denialsService, documentsService } from "../../services";
import type { CitedDocument, DenialExplanation as Explanation, ExplanationSentence, ExplanationSource, Language, NoticeAnswer, RequestedReason } from "../../types/api";
import { DENIAL_TEXT } from "./denial-i18n";
import { chosenLanguage, setDenialLanguage, useDenialLanguage } from "./denial-language";
import { SUPPORT_REASONS } from "./denial-text";
import { EXPLANATION_TEXT, reviewMeta, statusMeta } from "./explanation-i18n";
import { DenialError, SupportDialog, type SupportDraft } from "./parts";

/** Where the history page can send someone: the questions, or the sources. */
export type ExplanationPart = "questions" | "sources";

/** Where the quoted words are in a text. Line breaks differ between a quote and its page, so any space matches any other. */
function find(text: string, quote: string): [number, number] | null {
  const words = quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const found = new RegExp(words.join("\\s+")).exec(text);
  return found && [found.index, found.index + found[0].length];
}

interface Passage { heading?: string; text: string }

/** Document text with the quoted words marked in one passage (`at`) and scrolled to. */
function Marked({ passages, at, quote, missing, label }: { passages: Passage[]; at: number; quote: string; missing: string; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const place = at < 0 ? null : find(passages[at]!.text, quote);
  useEffect(() => {
    const target = ref.current?.querySelector<HTMLElement>("mark") ?? ref.current?.querySelector<HTMLElement>("[data-at]");
    if (ref.current && target) ref.current.scrollTop = target.offsetTop - ref.current.clientHeight / 2;
  }, [passages, at, quote]);
  return (
    <>
      {!place && <p className="muted small">{missing}</p>}
      {/* The box scrolls, so it can be focused and moved through with the keyboard. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <div ref={ref} className="source-page" role="region" aria-label={label} tabIndex={0} lang="en">
        {passages.map((p, i) => (
          <div key={i} data-at={i === at || undefined}>
            {p.heading && <p className="source-heading">{p.heading}</p>}
            <pre>{i === at && place ? <>{p.text.slice(0, place[0])}<mark>{p.text.slice(...place)}</mark>{p.text.slice(place[1])}</> : p.text}</pre>
          </div>
        ))}
      </div>
    </>
  );
}

/** The whole plan document, open at the section the explanation used. The server gives it only for a cited document. */
function PlanText({ denialId, source, lang }: { denialId: string; source: ExplanationSource; lang: Language }) {
  const t = EXPLANATION_TEXT[lang];
  const [open, setOpen] = useState(false);
  const req = useRequest((signal) => denialsService.citedDocument(denialId, source.document_id!, signal));
  const toggle = () => {
    setOpen(!open);
    if (!open && req.state.status !== "success") void req.run();
  };
  const at = (d: CitedDocument) => {
    const here = (s: CitedDocument["sections"][number]) => s.heading === source.section && s.page === source.page_number;
    const exact = d.sections.findIndex((s) => here(s) && find(s.text, source.supporting_text));
    if (exact >= 0) return exact;
    const words = d.sections.findIndex((s) => find(s.text, source.supporting_text));
    return words >= 0 ? words : d.sections.findIndex(here);
  };
  const d = req.state.status === "success" ? req.state.data : null;
  return (
    <>
      <button type="button" className="link-button small" aria-expanded={open} onClick={toggle}>{open ? t.hidePlan : t.showPlan}</button>
      {open && req.state.status === "loading" && <LoadingState label={t.pageLoading} />}
      {open && req.state.status === "error" && <DenialError error={req.state.error} lang={lang} onRetry={() => void req.run()} />}
      {open && d && (
        <>
          <p className="small">
            <strong lang="en">{d.title}</strong> · {t.version} {d.version}{d.effective_date && ` · ${t.valid(formatDate(d.effective_date))}`}
          </p>
          {!d.is_latest_version && <Alert tone="warning">{t.older}</Alert>}
          <Marked passages={d.sections.map((s) => ({ heading: [s.heading, s.page && t.page(s.page)].filter(Boolean).join(" · "), text: s.text }))} at={at(d)} quote={source.supporting_text} missing={t.notOnPage} label={`${d.title}, ${source.section ?? t.version + " " + d.version}`} />
        </>
      )}
    </>
  );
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
      {open && req.state.status === "error" && <DenialError error={req.state.error} lang={lang} onRetry={() => void req.run()} />}
      {open && req.state.status === "success" && (page?.text ? <Marked passages={[{ text: page.text }]} at={0} quote={source.supporting_text} missing={t.notOnPage} label={`${source.title}, ${t.page(source.page_number!)}`} /> : <p className="muted small">{t.pageUnreadable}</p>)}
    </>
  );
}

function where(s: ExplanationSource, lang: Language): string {
  const t = EXPLANATION_TEXT[lang];
  if (s.traceability === "RECORD") return t.fromRecord;
  return [s.version && `${t.version} ${s.version}`, s.page_number ? t.page(s.page_number) : t.noPages, s.section && `${t.section}: ${s.section}`].filter(Boolean).join(" · ");
}

function Sources({ items, lang, prefix, denialId }: { items: ExplanationSource[]; lang: Language; prefix: string; denialId: string }) {
  return (
    <ul className="plain-list explain-sources">
      {items.map((s, i) => (
        <li key={s.source_id}>
          <details id={`${prefix}-${s.source_id}`}>
            <summary><strong>[{i + 1}]</strong> {s.title} <span className="muted small">· {where(s, lang)}</span></summary>
            <blockquote lang="en">{s.supporting_text}</blockquote>
            {s.opens_in === "UPLOADED_DOCUMENT" && s.document_id && <PageText source={s} lang={lang} />}
            {s.opens_in === "PLAN_DOCUMENT" && s.document_id && <PlanText denialId={denialId} source={s} lang={lang} />}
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
function WithSources({ denialId, sources, lang, label, startOpen = false, children }: { denialId: string; sources: ExplanationSource[]; lang: Language; label: ReactNode; startOpen?: boolean; children: (open: (id: string) => void) => ReactNode }) {
  const prefix = useId();
  const [shown, setShown] = useState(startOpen);
  const list = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (startOpen) list.current?.scrollIntoView?.({ block: "start" });
  }, [startOpen]);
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
        <details ref={list} className="section" open={shown} onToggle={(e) => e.target === e.currentTarget && setShown(e.currentTarget.open)}>
          <summary>{label}</summary>
          <Sources items={sources} lang={lang} prefix={prefix} denialId={denialId} />
        </details>
      )}
    </>
  );
}

function Answer({ denialId, item, onPerson }: { denialId: string; item: NoticeAnswer; onPerson?: (reason: RequestedReason) => void }) {
  const t = EXPLANATION_TEXT[item.language];
  return (
    <li>
      <p className="notice-question"><span className="sr-only">{t.you}: </span>{item.question}</p>
      <div className="notice-answer" lang={item.language} aria-label={t.answer} role="group">
        <WithSources denialId={denialId} sources={item.sources} lang={item.language} label={t.sourceCount(item.sources.length)}>
          {(open) => <Sentences items={item.sentences} sources={item.sources} lang={item.language} onSource={open} />}
        </WithSources>
        {item.escalation_reason && onPerson && <Button variant="secondary" className="btn-sm" onClick={() => onPerson(item.escalation_reason!)}>{DENIAL_TEXT[item.language].askPerson}</Button>}
      </div>
    </li>
  );
}

function Questions({ id, lang, suggested, focus, onPerson }: { id: string; lang: Language; suggested: string[]; focus: boolean; onPerson?: (reason: RequestedReason) => void }) {
  const t = EXPLANATION_TEXT[lang];
  const history = useRequest((signal) => denialsService.questions(id, signal));
  const [items, setItems] = useState<NoticeAnswer[]>([]);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const retry = useRef<{ message: string; key: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (focus) input.current?.focus();
  }, [focus]);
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
      {history.state.status === "error" && <DenialError error={history.state.error} lang={lang} onRetry={() => void history.run().then((r) => r && setItems(r.items))} />}
      {items.length === 0 && !pending && <p className="muted small">{t.noQuestions}</p>}
      <ol className="plain-list" aria-live="polite">
        {items.map((a) => <Answer key={a.message_id} denialId={id} item={a} onPerson={onPerson} />)}
        {pending && <li><p className="notice-question">{pending}</p><LoadingState label={t.thinking} /></li>}
      </ol>
      <div ref={end} />
      <div className="row">
        {options.map((q) => <button key={q} type="button" className="chip" disabled={Boolean(pending)} onClick={() => void ask(q)}>{q}</button>)}
      </div>
      {Boolean(error) && <DenialError error={error} lang={lang} />}
      <form className="notice-ask" onSubmit={submit}>
        <label htmlFor="notice-question" className="small">{t.askLabel}</label>
        <div className="row">
          <input ref={input} id="notice-question" type="text" maxLength={500} placeholder={t.askHint} value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" busy={Boolean(pending)} disabled={!text.trim()}>{t.send}</Button>
        </div>
      </form>
    </section>
  );
}

export function DenialExplanation({ denialId, readOnly = false, part = null, onWritten, onEscalated }: { denialId: string; readOnly?: boolean; part?: ExplanationPart | null; onWritten?: () => void; onEscalated?: () => void }) {
  const chosen = useDenialLanguage();
  const [data, setData] = useState<Explanation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [dialog, setDialog] = useState<RequestedReason | null>(null);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const stored = useRequest(async (signal) => {
    // The language the page is in; a support agent works in English. If it isn't written in that one, the latest is shown.
    const wanted = readOnly ? "en" : chosen;
    try {
      return await denialsService.explanation(denialId, signal, wanted);
    } catch (e) {
      if (isApiError(e) && e.code === "EXPLANATION_NOT_PREPARED") return denialsService.explanation(denialId, signal);
      throw e;
    }
  });
  const load = () => void stored.run().then((r) => {
    if (!r) return;
    // Nothing chosen yet, and not written in English: the page follows the language it was written in.
    if (!readOnly && !chosenLanguage()) setDenialLanguage(r.language);
    setData(r);
  });
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per notice
  }, [denialId]);

  // While a new language is being written the labels change first; the text on screen keeps its own until then.
  const lang: Language = data && (readOnly || !busy) ? data.language : readOnly ? "en" : chosen;
  const t = EXPLANATION_TEXT[lang];
  const words = DENIAL_TEXT[lang];
  const write = async (language: Language) => {
    setBusy(true);
    setError(null);
    try {
      setData(await denialsService.explain(denialId, language));
      onWritten?.();
    } catch (e) {
      setError(e);
      if (data) setDenialLanguage(data.language); // what is on screen stays in the language it is written in
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (!readOnly && data && !busy && chosen !== data.language) void write(chosen);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- written once for each language chosen
  }, [chosen, data, busy]);
  const send = async ({ reason, share, note }: SupportDraft) => {
    setSending(true);
    setError(null);
    try {
      const r = await denialsService.escalate(denialId, { reason, include_conversation: share, ...(note ? { note } : {}) });
      setSent(r.already_open ? words.supportAlready(r.case.case_number) : words.supportSent(r.case.case_number));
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
  if (!data && !busy && stored.state.status === "error" && !none) return <DenialError error={stored.state.error} lang={lang} onRetry={load} />;
  if (!data && !busy && stored.state.status !== "error") return <LoadingState label={words.loadingNotice} />;
  if (!data && readOnly) return null;
  const v = data?.validation;
  const reasons = SUPPORT_REASONS.filter((r) => data?.escalation.reasons.includes(r));
  const why = data?.sections.find((s) => s.key === "why")?.sentences.filter((s) => s.original_text && (s.basis === "NOTICE" || s.basis === "NEEDS_VERIFICATION" || s.basis === "INFERRED") && data.sources.some((x) => s.source_ids.includes(x.source_id) && x.kind === "DENIAL_NOTICE"));
  return (
    <section className="denial-explanation" aria-label={t.title} aria-busy={busy} lang={lang}>
      <div className="card-head">
        <div>
          <h2>{t.title}</h2>
          <p className="muted small">{t.intro}</p>
        </div>
      </div>
      {!data && !busy && <Button onClick={() => void write(chosen)}>{t.explain}</Button>}
      {busy && <LoadingState label={t.writing} />}
      {Boolean(error) && <DenialError error={error} lang={lang} />}
      {sent && <Alert tone="success"><span>{sent}</span> {data?.escalation.support_case && <Link to={`/cases?case=${data.escalation.support_case.case_id}`}>{words.caseLink}</Link>}</Alert>}
      {data && (
        <div className={busy ? "is-stale" : undefined}>
          {!data.is_current && !readOnly && (
            <Alert tone="warning">
              <p>{t.changed}</p>
              <Button variant="secondary" busy={busy} onClick={() => void write(lang)}>{t.update}</Button>
            </Alert>
          )}
          <div className="row"><MetaBadge meta={statusMeta(data.status, lang)} /> <MetaBadge meta={reviewMeta(data.human_review, lang)} /></div>
          <WithSources key={data.explanation_id} denialId={denialId} startOpen={part === "sources"} sources={data.sources} lang={lang} label={<h3 className="inline-heading">{t.sourceCount(data.sources.length)}</h3>}>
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
          {!readOnly && <Questions id={denialId} lang={lang} suggested={data.suggested_questions} focus={part === "questions"} onPerson={data.escalation.support_case ? undefined : setDialog} />}
          {!readOnly && !data.escalation.support_case && (
            <Button variant={data.escalation.recommended ? "primary" : "secondary"} onClick={() => setDialog(reasons[0] ?? "PERSON_REQUESTED")}>{words.askPerson}</Button>
          )}
        </div>
      )}
      {dialog && (
        <SupportDialog key={dialog} lang={lang} initial={dialog} canShare busy={sending} onCancel={() => setDialog(null)} onSend={(d) => void send(d)}>
          {reasons.length > 0 && <p className="small">{t.review.RECOMMENDED}: {reasons.map((r) => words.supportReason[r]).join("; ")}.</p>}
        </SupportDialog>
      )}
    </section>
  );
}
