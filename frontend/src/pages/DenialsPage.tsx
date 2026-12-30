// Denial help: upload an official denial notice, follow how it is read, then check, correct and confirm what it
// states, and have it explained. The upload uses POST /documents; everything after it is the /denials API.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ConfirmDialog } from "../components/ConfirmDialog";
import { MetaBadge } from "../components/status";
import { Alert, Button, EmptyState, LoadingState, PageHeader } from "../components/ui";
import { DenialExplanation, type ExplanationPart } from "../features/denials/DenialExplanation";
import { DenialReview } from "../features/denials/DenialReview";
import { ReviewResult } from "../features/denials/ReviewResult";
import { DENIAL_TEXT } from "../features/denials/denial-i18n";
import { useDenialLanguage } from "../features/denials/denial-language";
import { noticeMeta, stageIndex } from "../features/denials/denial-text";
import { NoticeTable } from "../features/denials/NoticeTable";
import { DenialError, DenialLanguage, SupportDialog, TranslationNote, type SupportDraft } from "../features/denials/parts";
import { Stages } from "../features/denials/Stages";
import { StartPanel } from "../features/denials/StartPanel";
import { useRequest } from "../hooks/useRequest";
import { formatDateTime } from "../lib/format";
import { denialsService, documentsService } from "../services";
import type { DenialDetail, RequestedReason } from "../types/api";
import { DownloadButton } from "./DocumentsPage";

const POLL_MS = 1500;
const POLL_LIMIT_MS = 150_000; // backend job timeout (120 s) plus margin
const RECENT = 5;

function Compare({ denial, onUpdated }: { denial: DenialDetail; onUpdated: (d: DenialDetail) => void }) {
  const lang = useDenialLanguage();
  const t = DENIAL_TEXT[lang];
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const docs = useRequest((signal) => documentsService.list(signal));
  const used = new Set([denial.document_id, ...denial.related_documents.map((r) => r.document_id)]);
  const run = async (action: () => Promise<DenialDetail>) => {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await action());
      setId("");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="section" onToggle={(e) => e.currentTarget.open && docs.state.status === "idle" && void docs.run()} open={denial.related_documents.length > 0 || undefined}>
      <summary>{t.compare(denial.related_documents.length)}</summary>
      <p className="muted small">{t.compareText}</p>
      <ul className="plain-list">
        {denial.related_documents.map((r) => (
          <li key={r.document_id}>
            {r.filename}{" "}
            <span className="muted small">
              · {t.compared(r.compared_field_count)}{!r.fully_readable && ` · ${t.notFully}`}
            </span>{" "}
            <button type="button" className="link-button small" disabled={busy} onClick={() => void run(() => denialsService.removeRelated(denial.denial_id, r.document_id))}>
              {t.remove}
            </button>
          </li>
        ))}
      </ul>
      {docs.state.status === "loading" && <LoadingState label={t.loadingDocs} />}
      {docs.state.status === "error" && <DenialError error={docs.state.error} lang={lang} onRetry={() => void docs.run()} />}
      {docs.state.status === "success" && (
        <div className="denial-existing">
          <div className="field">
            <label htmlFor="compare-doc">{t.yourDocs}</label>
            <select id="compare-doc" value={id} onChange={(e) => setId(e.target.value)}>
              <option value="">{t.pick}</option>
              {docs.state.data.items
                .filter((d) => !used.has(d.document_id) && d.scan_status !== "QUARANTINED")
                .map((d) => (
                  <option key={d.document_id} value={d.document_id}>
                    {d.original_filename}
                  </option>
                ))}
            </select>
          </div>
          <Button variant="secondary" busy={busy} disabled={!id} onClick={() => void run(() => denialsService.addRelated(denial.denial_id, id))}>
            {t.compareGo}
          </Button>
        </div>
      )}
      <p className="small">
        {t.notUploaded} <Link to="/documents">{t.documentsLink}</Link>
      </p>
      {Boolean(error) && <DenialError error={error} lang={lang} />}
    </details>
  );
}

type View = "details" | "explanation";

function NoticePanel({ id, view, part, onView, onChanged, onRemoved }: { id: string; view: View; part: ExplanationPart | null; onView: (v: View) => void; onChanged: () => void; onRemoved: () => void }) {
  const lang = useDenialLanguage();
  const t = DENIAL_TEXT[lang];
  const req = useRequest((signal) => denialsService.get(id, signal));
  const [updated, setUpdated] = useState<DenialDetail | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [dialog, setDialog] = useState<"replace" | "help" | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const since = useRef<number | null>(null);
  useEffect(() => {
    void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the panel is keyed by id
  }, [id]);
  useEffect(() => {
    if (req.state.status === "success") setUpdated(req.state.data);
  }, [req.state]);

  const d = updated;
  const active = d?.status === "PROCESSING";
  useEffect(() => {
    if (!active) {
      if (since.current !== null) onChanged();
      since.current = null;
      return;
    }
    since.current ??= Date.now();
    if (Date.now() - since.current > POLL_LIMIT_MS) {
      setExpired(true);
      return;
    }
    const timer = setTimeout(() => void req.refresh(), POLL_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-arm on every new result
  }, [d]);

  if (!d) return req.state.status === "error" ? <DenialError error={req.state.error} lang={lang} onRetry={() => void req.run()} /> : <LoadingState label={t.loadingNotice} />;

  const readable = d.fields.length > 0 && !active && d.status !== "NOT_A_DENIAL_NOTICE";
  const shown: View = readable ? view : "details";
  const apply = (next: DenialDetail) => {
    setUpdated(next);
    onChanged();
  };
  const act = async (name: string, action: () => Promise<unknown>) => {
    setBusy(name);
    setError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(null);
      setDialog(null);
    }
  };
  const readAgain = (treatAsDenial = false) =>
    act("again", async () => {
      setExpired(false);
      apply(await denialsService.reprocess(d.denial_id, treatAsDenial));
    });
  const askForHelp = ({ reason, note }: SupportDraft) =>
    act("help", async () => {
      const r = await denialsService.requestSupport(d.denial_id, { reason, ...(note ? { note } : {}) });
      setSent(r.already_open ? t.supportAlready(r.case.case_number) : t.supportSent(r.case.case_number));
      await req.refresh();
      onChanged();
    });
  const broken = d.status === "FAILED" || d.status === "UNREADABLE";
  // The same file gives the same result unless reading stopped for a reason outside the file.
  const retryHelps = d.status === "FAILED" && d.processing_history[0]?.error_code !== "PDF_PARSE_ERROR";
  const likelyReason: RequestedReason = broken ? "DOCUMENT_UNREADABLE" : d.fields.some((f) => f.issue === "CONFLICTING_VALUES") ? "EVIDENCE_CONFLICTS" : "PERSON_REQUESTED";
  const buttons = (
    <>
      <Button variant="secondary" onClick={() => setDialog("replace")} disabled={Boolean(d.support_case)}>
        {broken ? t.clearer : t.replace}
      </Button>
      {!d.support_case && (
        <Button variant="secondary" onClick={() => setDialog("help")}>
          {t.askPerson}
        </Button>
      )}
      <Button variant="ghost" busy={busy === "again"} onClick={() => void readAgain()}>
        {t.readAgain}
      </Button>
    </>
  );

  return (
    <section className="card section" aria-label={t.noticeLabel}>
      <div className="card-head">
        <div>
          <h2>{d.original_filename}</h2>
          <p className="muted small">
            {t.chose}: {t.kind[d.chosen_type]} · {t.added}: {formatDateTime(d.created_at)}
          </p>
        </div>
        <MetaBadge meta={noticeMeta({ status: d.status, explanation_state: null }, lang)} />
      </div>
      {sent && <Alert tone="success">{sent}</Alert>}
      {d.support_case && (
        <Alert tone="info" title={t.caseTitle}>
          {t.caseText} <span className="mono">{d.support_case.case_number}</span> · {t.caseStatus}: {t.caseState[d.support_case.status]}. <Link to={`/cases?case=${d.support_case.case_id}`}>{t.caseLink}</Link>
        </Alert>
      )}
      {req.state.status === "error" && <DenialError error={req.state.error} lang={lang} onRetry={() => void req.refresh()} />}
      {active && !expired && req.state.status !== "error" && <Stages current={stageIndex(d.stage)} note={d.stage === "OCR" ? t.ocrNote : undefined} lang={lang} />}
      {active && expired && (
        <Alert tone="warning" title={t.slowTitle}>
          <p>{t.slow}</p>
          <Button variant="secondary" onClick={() => {
            since.current = null;
            setExpired(false);
            void req.refresh();
          }}>
            {t.checkAgain}
          </Button>
        </Alert>
      )}
      {broken && (
        <>
          <Alert tone="danger" title={d.status === "UNREADABLE" ? t.unreadableTitle : t.failedTitle}>
            {(lang === "en" && d.error_detail) || (d.status === "UNREADABLE" ? t.unreadable : t.failed)} {t.nothingRead}
          </Alert>
          <p className="record-title">{t.whatNow}</p>
          <ul>
            {retryHelps ? <><li>{t.tipRetry}</li><li>{t.tipClearer}</li></> : <><li>{t.tipClearer}</li><li>{t.tipRetryUnlikely}</li></>}
            <li>{t.tipPerson}</li>
          </ul>
        </>
      )}
      {d.status === "NOT_A_DENIAL_NOTICE" && (
        <Alert tone="warning" title={t.notDenialTitle}>
          <p>{d.notice_type === "OTHER_INSURANCE_DOCUMENT" ? t.notDenialOther : t.notDenialUnknown} {t.notDenial}</p>
          <Button variant="secondary" busy={busy === "again"} onClick={() => void readAgain(true)}>{t.itIsDenial}</Button>
        </Alert>
      )}
      {d.confirmed_at && d.status === "MORE_INFORMATION_REQUIRED" && <Alert tone="warning" title={t.moreTitle}>{t.more}</Alert>}
      {d.confirmed_at && d.status === "NEEDS_MANUAL_REVIEW" && <Alert tone="warning" title={t.manualTitle}>{t.manual}</Alert>}
      <ReviewResult denialId={d.denial_id} lang={lang} refreshKey={d.support_case?.status} />
      {readable && (
        <div className="view-tabs" role="tablist" aria-label={t.views}>
          {(["details", "explanation"] as const).map((v) => (
            <button key={v} type="button" role="tab" id={`tab-${v}`} aria-selected={shown === v} aria-controls="notice-view" tabIndex={shown === v ? 0 : -1} onClick={() => onView(v)}
              onKeyDown={(e) => {
                if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
                const other = v === "details" ? "explanation" : "details";
                onView(other);
                document.getElementById(`tab-${other}`)?.focus();
              }}>
              {v === "details" ? t.tabDetails : t.tabExplanation}
            </button>
          ))}
        </div>
      )}
      {readable ? (
        <div id="notice-view" role="tabpanel" aria-labelledby={`tab-${shown}`}>
          {shown === "explanation" ? (
            // A corrected or re-read notice gets a fresh look at whether its explanation is still current.
            <DenialExplanation key={d.updated_at} denialId={d.denial_id} part={part} onWritten={onChanged} onEscalated={() => { void req.refresh(); onChanged(); }} />
          ) : (
            <DenialReview denial={d} onUpdated={apply} actions={buttons} />
          )}
        </div>
      ) : d.fields.length > 0 && !active ? <DenialReview denial={d} onUpdated={apply} actions={buttons} /> : !active && <div className="row">{buttons}</div>}
      {readable && shown === "details" && d.confirmed_at && (
        <Button onClick={() => onView("explanation")}>{t.seeExplanation}</Button>
      )}
      {Boolean(error) && <DenialError error={error} lang={lang} />}
      {d.fields.length > 0 && !active && shown === "details" && <Compare denial={d} onUpdated={apply} />}
      {!active && (
        <details className="section">
          <summary>{t.history(d.processing_history.length)}</summary>
          <DownloadButton documentId={d.document_id} />
          <ul className="small plain-list">
            {d.processing_history.map((r) => (
              <li key={r.job_id}>
                {formatDateTime(r.created_at)}: {r.status === "FAILED" ? t.run.failed : r.completed_at ? t.run.read : t.run.going}
                {r.pages_ocr > 0 && ` · ${t.scanned(r.pages_ocr)}`}
                {r.error_detail && <span className="muted" lang="en"> · {r.error_detail}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      <ConfirmDialog open={dialog === "replace"} title={t.replaceTitle} confirmLabel={t.replaceYes} cancelLabel={t.cancel} tone="danger" busy={busy === "remove"} onCancel={() => setDialog(null)}
        onConfirm={() => void act("remove", () => denialsService.remove(d.denial_id)).then((ok) => ok && onRemoved())}>
        <p>{t.replaceText}</p>
      </ConfirmDialog>
      {dialog === "help" && <SupportDialog lang={lang} initial={likelyReason} busy={busy === "help"} onCancel={() => setDialog(null)} onSend={(draft) => void askForHelp(draft)} />}
    </section>
  );
}

export function DenialsPage() {
  const lang = useDenialLanguage();
  const t = DENIAL_TEXT[lang];
  const [params, setParams] = useSearchParams();
  const selected = params.get("notice");
  const list = useRequest((signal) => denialsService.list({ limit: RECENT }, signal));
  useEffect(() => {
    void list.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial load
  }, []);
  const view: View = params.get("view") === "explanation" ? "explanation" : "details";
  const wanted = params.get("part");
  const part = wanted === "questions" || wanted === "sources" ? wanted : null;
  const open = (id: string | null) => {
    setParams(id ? { notice: id } : {});
    void list.refresh();
  };
  const items = list.state.status === "success" ? list.state.data.items : [];
  return (
    <div lang={lang}>
      <PageHeader
        title={t.pageTitle}
        description={t.pageText}
        actions={
          <div className="denial-actions">
            {selected && <Button variant="secondary" onClick={() => open(null)}>{t.addAnother}</Button>}
            <DenialLanguage />
          </div>
        }
      />
      <TranslationNote />
      {selected ? (
        <NoticePanel key={selected} id={selected} view={view} part={part} onView={(v) => setParams({ notice: selected, ...(v === "explanation" ? { view: v } : {}) })} onChanged={() => void list.refresh()} onRemoved={() => open(null)} />
      ) : (
        <StartPanel onStarted={open} />
      )}
      <section className="section" aria-labelledby="denials-heading">
        <div className="card-head">
          <h2 id="denials-heading">{t.recent}</h2>
          {items.length > 0 && <Link to="/denials/history">{t.historyLink}</Link>}
        </div>
        {list.state.status === "loading" && <LoadingState label={t.loadingList} />}
        {list.state.status === "error" && <DenialError error={list.state.error} lang={lang} onRetry={() => void list.run()} />}
        {list.state.status === "success" && items.length === 0 && <EmptyState title={t.emptyTitle} />}
        {items.length > 0 && <NoticeTable items={items} lang={lang} selected={selected} onOpen={open} />}
      </section>
    </div>
  );
}
