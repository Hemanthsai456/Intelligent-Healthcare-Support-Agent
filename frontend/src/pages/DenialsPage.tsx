// Denial help: upload an official denial notice, follow how it is read, then check, correct and confirm what it
// states, and have it explained. The upload uses POST /documents; everything after it is the /denials API.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ConfirmDialog } from "../components/ConfirmDialog";
import { FileDropzone, type FileCheck } from "../components/FileDropzone";
import { MetaBadge } from "../components/status";
import { Alert, Button, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { DenialExplanation } from "../features/denials/DenialExplanation";
import { DenialReview } from "../features/denials/DenialReview";
import { CHOSEN_TYPE_TEXT, DENIAL_STATUS_META, NOTICE_TYPE_TEXT, STAGES, stageIndex } from "../features/denials/denial-text";
import { useRequest } from "../hooks/useRequest";
import { formatBytes, formatDate, formatDateTime } from "../lib/format";
import { denialsService, documentsService } from "../services";
import type { DenialChosenType, DenialDetail } from "../types/api";
import { DownloadButton } from "./DocumentsPage";

const POLL_MS = 1500;
const POLL_LIMIT_MS = 150_000; // backend job timeout (120 s) plus margin

/** The step being worked on. Only the upload has a real percentage, so only the upload shows one. */
function Stages({ current, sent, note }: { current: number; sent?: number; note?: string }) {
  return (
    <div role="status" aria-label="Progress">
      <ol className="denial-stages">
        {STAGES.map((label, i) => (
          <li key={label} className={i < current ? "done" : i === current ? "active" : ""} aria-current={i === current ? "step" : undefined}>
            <span aria-hidden="true">{i < current ? "✔" : i === current ? "◐" : "○"}</span> {label}
            {i < current && <span className="sr-only"> (done)</span>}
            {i === 0 && current === 0 && sent !== undefined && <span className="muted"> · {sent}% sent</span>}
          </li>
        ))}
      </ol>
      {note && <p className="muted small">{note}</p>}
    </div>
  );
}

function StartPanel({ onStarted }: { onStarted: (id: string) => void }) {
  const [kind, setKind] = useState<DenialChosenType>("NOT_SURE");
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<FileCheck | null>(null);
  const [existing, setExisting] = useState("");
  const [sent, setSent] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const docs = useRequest((signal) => documentsService.list(signal));
  useEffect(() => {
    void docs.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial load
  }, []);
  const usable = docs.state.status === "success" ? docs.state.data.items.filter((d) => d.scan_status !== "QUARANTINED") : [];

  const start = async (documentId?: string) => {
    setBusy(true);
    setError(null);
    try {
      let id = documentId;
      if (!id) {
        if (!file || !check?.ok) return;
        setSent(0);
        id = (await documentsService.uploadWithProgress(file, "DENIAL_NOTICE", setSent)).document_id;
      }
      onStarted((await denialsService.create(id, kind)).denial_id);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setSent(null);
    }
  };

  return (
    <section className="section card" aria-labelledby="denial-start">
      <h2 id="denial-start">Add a denial notice</h2>
      <Alert tone="info">Synthetic sample documents only. Don't upload real personal or health information.</Alert>
      <div className="field denial-kind">
        <label htmlFor="denial-kind">What was denied?</label>
        <select id="denial-kind" value={kind} disabled={busy} onChange={(e) => setKind(e.target.value as DenialChosenType)}>
          {(Object.keys(CHOSEN_TYPE_TEXT) as DenialChosenType[]).map((k) => (
            <option key={k} value={k}>
              {CHOSEN_TYPE_TEXT[k]}
            </option>
          ))}
        </select>
      </div>
      {!busy && (
        <FileDropzone
          onSelect={(f, c) => {
            setFile(f);
            setCheck(c);
            setError(null);
          }}
        />
      )}
      {file && check && (
        <div className="selected-file" aria-live="polite">
          <p>
            <strong>{file.name}</strong> <span className="muted">· {formatBytes(file.size)}</span>
          </p>
          {!check.ok && (
            <Alert tone="danger" title="This file can't be used">
              {check.reason}
            </Alert>
          )}
          {sent !== null ? (
            <Stages current={sent < 100 ? 0 : 1} sent={sent} />
          ) : (
            <Button disabled={!check.ok} busy={busy} onClick={() => void start()}>
              Upload and read
            </Button>
          )}
        </div>
      )}
      {usable.length > 0 && !busy && !file && (
        <div className="denial-existing">
          <div className="field">
            <label htmlFor="denial-existing">Or use a document you already uploaded</label>
            <select id="denial-existing" value={existing} onChange={(e) => setExisting(e.target.value)}>
              <option value="">Choose…</option>
              {usable.map((d) => (
                <option key={d.document_id} value={d.document_id}>
                  {d.original_filename} ({formatDateTime(d.created_at)})
                </option>
              ))}
            </select>
          </div>
          <Button variant="secondary" disabled={!existing} onClick={() => void start(existing)}>
            Use this document
          </Button>
        </div>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

function Compare({ denial, onUpdated }: { denial: DenialDetail; onUpdated: (d: DenialDetail) => void }) {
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
      <summary>Compare with another document ({denial.related_documents.length})</summary>
      <p className="muted small">For example a referral or a bill for the same service. Differences are shown to you; none is chosen for you.</p>
      <ul className="plain-list">
        {denial.related_documents.map((r) => (
          <li key={r.document_id}>
            {r.filename}{" "}
            <span className="muted small">
              · {r.compared_field_count} detail{r.compared_field_count === 1 ? "" : "s"} compared{!r.fully_readable && " · not fully readable"}
            </span>{" "}
            <button type="button" className="link-button small" disabled={busy} onClick={() => void run(() => denialsService.removeRelated(denial.denial_id, r.document_id))}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      {docs.state.status === "loading" && <LoadingState label="Loading your documents…" />}
      {docs.state.status === "error" && <ErrorState error={docs.state.error} onRetry={() => void docs.run()} />}
      {docs.state.status === "success" && (
        <div className="denial-existing">
          <div className="field">
            <label htmlFor="compare-doc">Your documents</label>
            <select id="compare-doc" value={id} onChange={(e) => setId(e.target.value)}>
              <option value="">Choose…</option>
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
            Compare
          </Button>
        </div>
      )}
      <p className="small">
        Not uploaded yet? Add it on the <Link to="/documents">Documents</Link> page first.
      </p>
      {Boolean(error) && <ErrorState error={error} />}
    </details>
  );
}

type View = "details" | "explanation";

function NoticePanel({ id, view, onView, onChanged, onRemoved }: { id: string; view: View; onView: (v: View) => void; onChanged: () => void; onRemoved: () => void }) {
  const req = useRequest((signal) => denialsService.get(id, signal));
  const [updated, setUpdated] = useState<DenialDetail | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [dialog, setDialog] = useState<"replace" | "help" | null>(null);
  const [note, setNote] = useState("");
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

  if (!d) return req.state.status === "error" ? <ErrorState error={req.state.error} onRetry={() => void req.run()} /> : <LoadingState label="Loading notice…" />;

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
  const askForHelp = () =>
    act("help", async () => {
      await denialsService.requestSupport(d.denial_id, note.trim() || undefined);
      await req.refresh();
      onChanged();
    });
  const buttons = (
    <>
      <Button variant="secondary" onClick={() => setDialog("replace")} disabled={Boolean(d.support_case)}>
        Replace document
      </Button>
      {!d.support_case && (
        <Button variant="secondary" onClick={() => setDialog("help")}>
          Ask a person for help
        </Button>
      )}
      <Button variant="ghost" busy={busy === "again"} onClick={() => void readAgain()}>
        Read again
      </Button>
    </>
  );

  return (
    <section className="card section" aria-label="Denial notice">
      <div className="card-head">
        <div>
          <h2>{d.original_filename}</h2>
          <p className="muted small">
            You chose: {CHOSEN_TYPE_TEXT[d.chosen_type]} · added {formatDateTime(d.created_at)}
          </p>
        </div>
        <MetaBadge meta={DENIAL_STATUS_META[d.status]} />
      </div>
      {d.support_case && (
        <Alert tone="success" title="A person will look at this">
          Support case <span className="mono">{d.support_case.case_number}</span> is open. <Link to="/cases">See your support cases</Link>.
        </Alert>
      )}
      {active && !expired && (
        <Stages current={stageIndex(d.stage)} note={d.stage === "OCR" ? "This page is a scan, so its text is being recognised. That can take up to a minute." : undefined} />
      )}
      {active && expired && (
        <Alert tone="warning" title="Still not finished">
          Reading is taking longer than expected. Come back later to see the result.
        </Alert>
      )}
      {(d.status === "FAILED" || d.status === "UNREADABLE") && (
        <Alert tone="danger" title={d.status === "UNREADABLE" ? "The document couldn't be read" : "Reading failed"}>
          {d.error_detail ?? "No readable text was found."} Nothing was extracted, so nothing is reported as missing. Try a clearer copy, or ask a person for help.
        </Alert>
      )}
      {d.status === "NOT_A_DENIAL_NOTICE" && (
        <Alert tone="warning" title="This doesn't look like a denial notice">
          <p>
            {d.notice_type === "OTHER_INSURANCE_DOCUMENT" ? "It looks like another insurance document." : "Its type wasn't recognised."} If it is a denial notice, we can read it as one. Otherwise,
            replace it.
          </p>
          <Button variant="secondary" busy={busy === "again"} onClick={() => void readAgain(true)}>
            It is a denial notice
          </Button>
        </Alert>
      )}
      {d.confirmed_at && d.status === "MORE_INFORMATION_REQUIRED" && (
        <Alert tone="warning" title="More information is needed">
          Important details are still missing or unreadable. Correct them below, upload a clearer copy, or ask a person for help.
        </Alert>
      )}
      {d.confirmed_at && d.status === "NEEDS_MANUAL_REVIEW" && (
        <Alert tone="warning" title="A person should check this">
          Your confirmation is saved, but some details still need a person's check. You can ask for help below.
        </Alert>
      )}
      {readable && (
        <div className="view-tabs" role="tablist" aria-label="Notice views">
          {(["details", "explanation"] as const).map((v) => (
            <button key={v} type="button" role="tab" id={`tab-${v}`} aria-selected={shown === v} aria-controls="notice-view" tabIndex={shown === v ? 0 : -1} onClick={() => onView(v)}
              onKeyDown={(e) => {
                if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
                const other = v === "details" ? "explanation" : "details";
                onView(other);
                document.getElementById(`tab-${other}`)?.focus();
              }}>
              {v === "details" ? "Check the details" : "Explanation"}
            </button>
          ))}
        </div>
      )}
      {readable ? (
        <div id="notice-view" role="tabpanel" aria-labelledby={`tab-${shown}`}>
          {shown === "explanation" ? (
            // A corrected or re-read notice gets a fresh look at whether its explanation is still current.
            <DenialExplanation key={d.updated_at} denialId={d.denial_id} onEscalated={() => { void req.refresh(); onChanged(); }} />
          ) : (
            <DenialReview denial={d} onUpdated={apply} actions={buttons} />
          )}
        </div>
      ) : d.fields.length > 0 && !active ? <DenialReview denial={d} onUpdated={apply} actions={buttons} /> : !active && <div className="row">{buttons}</div>}
      {readable && shown === "details" && d.confirmed_at && (
        <Button onClick={() => onView("explanation")}>See the explanation</Button>
      )}
      {Boolean(error) && <ErrorState error={error} />}
      {d.fields.length > 0 && !active && shown === "details" && <Compare denial={d} onUpdated={apply} />}
      {!active && (
        <details className="section">
          <summary>Original document and reading history ({d.processing_history.length})</summary>
          <DownloadButton documentId={d.document_id} />
          <ul className="small plain-list">
            {d.processing_history.map((r) => (
              <li key={r.job_id}>
                {formatDateTime(r.created_at)}: {r.status === "FAILED" ? "failed" : r.completed_at ? "read" : "in progress"}
                {r.pages_ocr > 0 && ` · ${r.pages_ocr} scanned page${r.pages_ocr === 1 ? "" : "s"}`}
                {r.error_detail && <span className="muted"> · {r.error_detail}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      <ConfirmDialog open={dialog === "replace"} title="Replace this document?" confirmLabel="Remove and replace" tone="danger" busy={busy === "remove"} onCancel={() => setDialog(null)}
        onConfirm={() => void act("remove", () => denialsService.remove(d.denial_id)).then((ok) => ok && onRemoved())}>
        <p>The file, what was read from it and your corrections are deleted. This can't be undone. You can then upload another copy.</p>
      </ConfirmDialog>
      <ConfirmDialog open={dialog === "help"} title="Ask a person for help?" confirmLabel="Send request" busy={busy === "help"} onCancel={() => setDialog(null)} onConfirm={() => void askForHelp()}>
        <p>This opens a support case. The assigned support agent can see this notice, what was read from it and the documents you compared.</p>
        <div className="field">
          <label htmlFor="help-note">What do you need help with? (optional)</label>
          <textarea id="help-note" rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      </ConfirmDialog>
    </section>
  );
}

export function DenialsPage() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("notice");
  const list = useRequest((signal) => denialsService.list(signal));
  useEffect(() => {
    void list.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial load
  }, []);
  const view: View = params.get("view") === "explanation" ? "explanation" : "details";
  const open = (id: string | null) => {
    setParams(id ? { notice: id } : {});
    void list.refresh();
  };
  return (
    <>
      <PageHeader
        title="Denial help"
        description="Upload an official denial notice to see what it states, check it and have it explained in English, Telugu or Hindi. This page doesn't decide whether a denial is right."
        actions={selected ? <Button variant="secondary" onClick={() => open(null)}>Add another notice</Button> : undefined}
      />
      {selected ? <NoticePanel key={selected} id={selected} view={view} onView={(v) => setParams({ notice: selected, ...(v === "explanation" ? { view: v } : {}) })} onChanged={() => void list.refresh()} onRemoved={() => open(null)} /> : <StartPanel onStarted={open} />}
      <section className="section" aria-labelledby="denials-heading">
        <h2 id="denials-heading">Your denial notices</h2>
        {list.state.status === "loading" && <LoadingState label="Loading notices…" />}
        {list.state.status === "error" && <ErrorState error={list.state.error} onRetry={() => void list.run()} />}
        {list.state.status === "success" && list.state.data.items.length === 0 && <EmptyState title="No denial notices yet">Notices you add are listed here for 30 days.</EmptyState>}
        {list.state.status === "success" && list.state.data.items.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Notice</th>
                  <th scope="col">Type</th>
                  <th scope="col">Reference</th>
                  <th scope="col">Notice date</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {list.state.data.items.map((n) => (
                  <tr key={n.denial_id} aria-current={n.denial_id === selected ? "true" : undefined}>
                    <td>
                      <button type="button" className="link-button" onClick={() => open(n.denial_id)}>
                        {n.original_filename}
                      </button>
                    </td>
                    <td>{n.notice_type ? NOTICE_TYPE_TEXT[n.notice_type] : "—"}</td>
                    <td className="mono">{n.reference_number ?? "—"}</td>
                    <td>{n.notice_date ? formatDate(n.notice_date) : "—"}</td>
                    <td>
                      <MetaBadge meta={DENIAL_STATUS_META[n.status]} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
