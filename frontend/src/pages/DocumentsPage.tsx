// Phase 6 document workspace: upload (POST /documents), list, analysis (POST /documents/{id}/analyze)
// and results polled from GET /documents/{id}. Everything shown comes from the backend; nothing here
// computes a field status, and upload success is never presented as analysis success.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { FileDropzone, type FileCheck } from "../components/FileDropzone";
import {
  FIELD_STATUS_META,
  JOB_STATUS_META,
  SCAN_STATUS_META,
  MetaBadge,
  QUALITY_CHECK_META,
  QUALITY_STATUS_META,
  REVIEW_DECISION_META,
} from "../components/status";
import { Alert, Button, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { useSession } from "../features/auth/session";
import { useRequest } from "../hooks/useRequest";
import { config } from "../lib/config";
import { documentTypeLabel, formatBytes, formatDateTime, humanize } from "../lib/format";
import { documentsService } from "../services";
import type {
  DeclaredPurpose,
  DocumentDetail,
  DocumentField,
  DocumentText,
  JobDetail,
  ReviewItem,
} from "../types/api";

const POLL_MS = 2000;
const POLL_LIMIT_MS = 150_000; // backend job timeout (120 s) plus margin
const ACTIVE = new Set(["QUEUED", "RUNNING"]);

const PAGE_STATUS_TEXT: Record<string, string> = {
  OK: "Read",
  EMPTY: "Blank page",
  PARTIAL: "Partly read",
  LOW_QUALITY: "Low OCR quality",
  UNREADABLE: "Could not be read",
};

const CHECK_TEXT: Record<string, string> = {
  FILE_READABLE: "File opened",
  BLANK_PAGES: "Blank pages",
  UNREADABLE_PAGES: "Unreadable pages",
  HANDWRITING: "Handwriting",
  LOW_RESOLUTION: "Image resolution",
  BLUR: "Sharpness",
  CROPPED: "Cut-off edges",
  DUPLICATE_CONTENT: "Duplicate content",
};

const ENGINE_TEXT: Record<string, string> = {
  LABEL_RULE: "found next to its label",
  PATTERN_RULE: "found by its format",
  LLM_GROUNDED: "found by the AI reader and matched to the page",
  LABEL_MEANING: "found next to a label with the same meaning; please check",
  VALUE_SHAPE: "the only value on the page with this shape; please check",
};

export const REVIEW_REASON_TEXT: Record<string, string> = {
  LOW_FIELD_CONFIDENCE: "Low confidence",
  LOW_CONFIDENCE: "Low OCR confidence",
  INCONSISTENT: "Conflicting values",
  ILLEGIBLE: "Couldn't be read clearly",
  INVALID_FORMAT: "Unexpected format",
  LOW_TYPE_CONFIDENCE: "Document type unclear",
  QUALITY_POOR: "Poor file quality",
};

/** Confidence as a percentage with a plain-language band; a heuristic, not a probability. */
export function confidenceText(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const band = value >= 0.85 ? "high" : value >= 0.6 ? "medium" : "low";
  return `${band} (${Math.round(value * 100)}%)`;
}

function reviewFor(items: ReviewItem[] | undefined, fieldName: string): ReviewItem | undefined {
  return items?.find((i) => i.item_type === "FIELD" && i.field_name === fieldName);
}

export function ReviewNote({ item }: { item: ReviewItem }) {
  if (item.status === "OPEN") {
    return (
      <p className="small">
        <MetaBadge meta={REVIEW_DECISION_META.OPEN} />{" "}
        <span className="muted">{REVIEW_REASON_TEXT[item.reason] ?? humanize(item.reason)}</span>
      </p>
    );
  }
  return (
    <p className="small">
      <MetaBadge meta={REVIEW_DECISION_META[item.decision ?? "CONFIRMED"]} />
      {item.decision === "CORRECTED" && item.reviewer_value && <span> should read: <span className="mono">{item.reviewer_value}</span></span>}
      {item.reviewed_at && <span className="muted"> · {formatDateTime(item.reviewed_at)}</span>}
    </p>
  );
}

const PAGE_WARNING_TEXT: Record<string, string> = {
  OCR_HANDWRITING_NEEDS_CHECK: "Handwriting: please check the text below",
};

function UnclearText({ text, unclear }: { text: string; unclear: string[] }) {
  const wanted = new Set(unclear.map((w) => w.toLowerCase()));
  return (
    <p className="message-text read-text">
      {/* Plain text rendering: document content is never interpreted as HTML. */}
      {text.split(/(\s+)/).map((part, index) =>
        wanted.has(part.toLowerCase()) ? (
          <mark key={index} title="The system wasn't sure of this word">{part}</mark>
        ) : (
          part
        ),
      )}
    </p>
  );
}

function ReadTextPages({ pages }: { pages: DocumentText["pages"] }) {
  const handwritten = pages.some((p) => p.handwritten);
  const unclear = pages.some((p) => p.unclear_words.length > 0);
  if (!pages.some((p) => p.text)) return <p className="muted">No text could be read from this document.</p>;
  return (
    <>
      <p className="muted small">
        Compare this with your original document.
        {handwritten && " It includes handwriting, which the system can misread, even when it seems confident."}
        {unclear && " Highlighted words were especially unclear."}
      </p>
      {pages.map((p) => (
        <section key={p.page_number} className="read-page" aria-label={`Page ${p.page_number}`}>
          {pages.length > 1 && <h4>Page {p.page_number}</h4>}
          {p.text ? <UnclearText text={p.text} unclear={p.unclear_words} /> : <p className="muted">Nothing could be read on this page.</p>}
        </section>
      ))}
    </>
  );
}

function ReadText({ documentId, jobId }: { documentId: string; jobId: string }) {
  const text = useRequest((signal) => documentsService.text(documentId, signal));
  useEffect(() => {
    void text.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read again after each analysis
  }, [documentId, jobId]);
  return (
    <section className="section" aria-label="What we read">
      <h3>What we read from your document</h3>
      {text.state.status === "loading" && <LoadingState label="Reading your document. Handwriting can take up to a minute…" />}
      {text.state.status === "error" && <ErrorState error={text.state.error} onRetry={() => void text.run()} />}
      {text.state.status === "success" && <ReadTextPages pages={text.state.data.pages} />}
    </section>
  );
}

function FieldValue({ field }: { field: DocumentField }) {
  if (field.raw_value === null) {
    return <span className="muted">{field.validation_status === "ABSENT" ? "Not found" : "Not readable"}</span>;
  }
  return (
    <>
      <span className="mono">{field.raw_value}</span>
      {field.normalized_value && field.normalized_value !== field.raw_value && (
        <span className="muted small"> → {field.normalized_value}</span>
      )}
    </>
  );
}

export function FieldTable({ fields, reviews }: { fields: DocumentField[]; reviews?: ReviewItem[] }) {
  if (fields.length === 0) {
    return <p className="muted">This isn't a form with set fields, so no fields were picked out.</p>;
  }
  return (
    <div className="table-wrap">
      <table aria-label="Extracted fields">
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Value in document</th>
            <th scope="col">Check</th>
            <th scope="col">Confidence</th>
            <th scope="col">Source</th>
          </tr>
        </thead>
        <tbody>
          {fields.map((f) => (
            <tr key={f.field_id}>
              <td>{humanize(f.field_name)}</td>
              <td>
                <FieldValue field={f} />
              </td>
              <td>
                <MetaBadge meta={FIELD_STATUS_META[f.validation_status]} />
                {f.validation_message && <p className="muted small">{f.validation_message}</p>}
                {reviewFor(reviews, f.field_name) && <ReviewNote item={reviewFor(reviews, f.field_name)!} />}
              </td>
              <td className="small">{confidenceText(f.field_confidence) ?? <span className="muted">—</span>}</td>
              <td className="small">
                {f.source_page ? `Page ${f.source_page}` : "—"}
                {f.extraction_method && <span className="muted"> · {f.extraction_method === "OCR" ? "OCR" : "Text"}</span>}
                {f.confidence !== null && <span className="muted"> · OCR {Math.round(f.confidence * 100)}%</span>}
                {f.engine && <p className="muted small">{ENGINE_TEXT[f.engine] ?? humanize(f.engine)}</p>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function JobResult({ job, canCheckReadiness, documentId }: { job: JobDetail; canCheckReadiness: boolean; documentId: string }) {
  const meta = JOB_STATUS_META[job.status];
  return (
    <>
      <div className="card-head">
        <MetaBadge meta={meta} />
        {job.detected_document_type && (
          <span className="muted small">
            Detected type: {documentTypeLabel(job.detected_document_type)}
            {confidenceText(job.classification_confidence) && <> · confidence {confidenceText(job.classification_confidence)}</>}
          </span>
        )}
        {job.quality_status && <MetaBadge meta={QUALITY_STATUS_META[job.quality_status]} />}
      </div>
      <p className="muted small">{meta.help}</p>
      {job.detected_document_type === "UNRECOGNIZED" && job.status !== "FAILED" && (
        <p className="small">The type of this document wasn't clear enough to decide, so a person will need to check it.</p>
      )}
      {(job.classification_signals?.length ?? 0) > 0 && (
        <details className="section">
          <summary>Why this type</summary>
          <ul className="small">
            {job.classification_signals!.map((sig) => (
              <li key={sig}>{sig}</li>
            ))}
          </ul>
        </details>
      )}
      {(job.quality_checks?.length ?? 0) > 0 && job.quality_status && (
        <details className="section" open={job.quality_status !== "GOOD"}>
          <summary>Quality checks · {QUALITY_STATUS_META[job.quality_status].help}</summary>
          <ul className="small plain-list">
            {job.quality_checks!.map((c) => (
              <li key={c.code}>
                <MetaBadge meta={QUALITY_CHECK_META[c.status]} />{" "}
                {CHECK_TEXT[c.code] ?? humanize(c.code)}: <span className="muted">{c.detail}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {job.status === "FAILED" && (
        <Alert tone="danger" title="No results">
          {job.error_detail ?? "The analysis failed."} No fields were extracted, so nothing is reported as present or missing.
        </Alert>
      )}
      {job.pages.length > 0 && (
        <div className="table-wrap">
          <table aria-label="Pages">
            <thead>
              <tr>
                <th scope="col">Page</th>
                <th scope="col">How it was read</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {job.pages.map((p) => (
                <tr key={p.page_number}>
                  <td>{p.page_number}</td>
                  <td>
                    {p.method === "OCR" ? "OCR" : p.method === "TEXT_LAYER" ? "Text layer" : "—"}
                    {p.ocr_confidence !== null && <span className="muted small"> · mean confidence {p.ocr_confidence}</span>}
                  </td>
                  <td>
                    {PAGE_STATUS_TEXT[p.status] ?? p.status}
                    {p.warning && <span className="muted small"> · {PAGE_WARNING_TEXT[p.warning] ?? humanize(p.warning)}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {job.status !== "FAILED" && (
        <>
          <Alert tone="info" title="Check every value">
            Values are copied from the document and checked for format only. They aren't verified as correct, and a
            missing or unreadable value isn't guessed. Confidence is an estimate of how reliably a value was read, not a
            probability that it is correct.
          </Alert>
          <ReadText documentId={documentId} jobId={job.job_id} />
          <FieldTable fields={job.fields} reviews={job.review_items} />
          {(job.open_review_items ?? 0) > 0 && (
            <p className="muted small">
              {job.open_review_items} value{job.open_review_items === 1 ? " is" : "s are"} waiting for a staff check. Support staff see
              them when this document is part of a support case. A staff check records what a person saw; it isn't an approval
              or a denial.
            </p>
          )}
          {job.warnings.length > 0 && (
            <details className="section">
              <summary>Warnings ({job.warnings.length})</summary>
              <ul className="small">
                {job.warnings.map((w) => (
                  <li key={w} className="mono">
                    {w}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {canCheckReadiness && (
            <Link className="btn btn-secondary" to={`/readiness?doc=${encodeURIComponent(documentId)}`}>
              Use in a readiness check
            </Link>
          )}
        </>
      )}
    </>
  );
}

function DocumentPanel({ documentId, onChanged }: { documentId: string; onChanged: () => void }) {
  const { can } = useSession();
  const detail = useRequest((signal) => documentsService.get(documentId, signal));
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<unknown>(null);
  const [pollExpired, setPollExpired] = useState(false);
  const pollStarted = useRef<number | null>(null);

  const lastDoc = useRef<DocumentDetail | null>(null);
  useEffect(() => {
    lastDoc.current = null;
    pollStarted.current = null;
    setPollExpired(false);
    void detail.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload when another document is selected
  }, [documentId]);

  if (detail.state.status === "success") lastDoc.current = detail.state.data;
  const doc: DocumentDetail | null = detail.state.status === "success" ? detail.state.data : lastDoc.current;
  const job = doc?.latest_job ?? null;
  const active = Boolean(job && ACTIVE.has(job.status));

  // Poll only while the backend reports a queued/running job, and stop after the job time limit.
  useEffect(() => {
    if (detail.state.status === "error") return;
    if (!active) {
      if (pollStarted.current !== null) onChanged();
      pollStarted.current = null;
      return;
    }
    pollStarted.current ??= Date.now();
    if (Date.now() - pollStarted.current > POLL_LIMIT_MS) {
      setPollExpired(true);
      return;
    }
    const timer = setTimeout(() => void detail.refresh(), POLL_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-arm on every new result
  }, [doc]);

  const analyze = async () => {
    setStarting(true);
    setStartError(null);
    try {
      await documentsService.analyze(documentId);
      pollStarted.current = Date.now();
      setPollExpired(false);
      await detail.refresh();
    } catch (err) {
      setStartError(err);
    } finally {
      setStarting(false);
    }
  };

  if (detail.state.status === "loading" && !doc) return <LoadingState label="Loading document…" />;
  if (detail.state.status === "error" && !doc) return <ErrorState error={detail.state.error} onRetry={() => void detail.run()} />;
  if (!doc) return null;

  return (
    <section className="card section" aria-label="Document analysis">
      <div className="card-head">
        <h2>{doc.original_filename}</h2>
        <span className="muted small">
          {formatBytes(doc.size_bytes)} · {doc.page_count} page{doc.page_count === 1 ? "" : "s"} · uploaded{" "}
          {formatDateTime(doc.created_at)}
        </span>
      </div>
      {doc.scan_status === "QUARANTINED" && (
        <Alert tone="danger" title="Quarantined">
          The upload scanner flagged this file. It is held apart and can't be opened or analyzed.
        </Alert>
      )}
      {doc.scan_status && doc.scan_status !== "QUARANTINED" && (
        <p className="small">
          <MetaBadge meta={SCAN_STATUS_META[doc.scan_status]} />
          {doc.scan_engine && <span className="muted"> by {doc.scan_engine}</span>}
        </p>
      )}
      {!job && doc.scan_status !== "QUARANTINED" && <p>Stored privately. It hasn't been analyzed yet.</p>}
      {doc.scan_status !== "QUARANTINED" && <DownloadButton documentId={doc.document_id} />}
      {job && active && (
        <p role="status">
          <MetaBadge meta={JOB_STATUS_META[job.status]} /> Checking again every few seconds…
        </p>
      )}
      {pollExpired && (
        <Alert tone="warning" title="Still not finished">
          The analysis is taking longer than expected. Refresh later to see its result.
        </Alert>
      )}
      {job && !active && <JobResult job={job} canCheckReadiness={can("readiness:create")} documentId={doc.document_id} />}
      {Boolean(startError) && <ErrorState error={startError} />}
      {!active && doc.scan_status !== "QUARANTINED" && (
        <Button variant={job ? "secondary" : "primary"} busy={starting} onClick={() => void analyze()}>
          {job ? "Analyze again" : "Analyze document"}
        </Button>
      )}
    </section>
  );
}

/** IHSA 2.0 Phase 10: asks for a link that works for a few minutes, then opens it. The file comes from the
 *  API (which checks access again and logs the download), never straight from the storage bucket. */
export function DownloadButton({ documentId, name }: { documentId: string; name?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [expires, setExpires] = useState<number | null>(null);
  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      const link = await documentsService.downloadLink(documentId);
      setExpires(Math.round(link.expires_in_seconds / 60));
      window.location.assign(new URL(link.url, new URL(config.apiBaseUrl, window.location.href).origin).toString());
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="small">
      <Button variant="secondary" busy={busy} aria-label={name && `Download ${name}`} onClick={() => void download()}>
        {name ? "Download" : "Download original"}
      </Button>
      {expires !== null && <span className="muted"> The download link works for {expires} minute{expires === 1 ? "" : "s"} and only for you.</span>}
      {Boolean(error) && <ErrorState error={error} />}
    </div>
  );
}

export function DocumentsPage() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("doc");
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<FileCheck | null>(null);
  const [purpose, setPurpose] = useState<DeclaredPurpose | "">("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<unknown>(null);
  const [uploaded, setUploaded] = useState<string | null>(null);
  const list = useRequest((signal) => documentsService.list(signal));

  useEffect(() => {
    void list.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial load
  }, []);

  const upload = async () => {
    if (!file || !check?.ok) return;
    setUploading(true);
    setUploadError(null);
    try {
      const doc = await documentsService.upload(file, purpose || undefined);
      setUploaded(doc.original_filename);
      setFile(null);
      setCheck(null);
      setParams({ doc: doc.document_id });
      void list.refresh();
    } catch (err) {
      setUploadError(err);
    } finally {
      setUploading(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Documents"
        description="Upload a sample document, then analyze it to extract and check its fields. Every extracted value must be reviewed by you."
      />
      <section className="section card" aria-labelledby="upload-heading">
        <h2 id="upload-heading">Upload a document</h2>
        <Alert tone="info">Sample documents only. Don't upload real personal or health information.</Alert>
        <FileDropzone
          onSelect={(f, c) => {
            setFile(f);
            setCheck(c);
            setUploaded(null);
            setUploadError(null);
          }}
        />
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
            <div className="field field-inline">
              <label htmlFor="doc-purpose">Purpose (optional)</label>
              <select id="doc-purpose" value={purpose} onChange={(e) => setPurpose(e.target.value as DeclaredPurpose | "")}>
                <option value="">Not specified</option>
                <option value="PA_REQUEST">Prior authorization request</option>
                <option value="SUPPORTING_DOCUMENT">Supporting document</option>
                <option value="OTHER">Other</option>
              </select>
            </div>
            <div className="row">
              <Button disabled={!check.ok} busy={uploading} onClick={() => void upload()}>
                Upload
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setFile(null);
                  setCheck(null);
                }}
              >
                Remove file
              </Button>
            </div>
          </div>
        )}
        {uploaded && (
          <Alert tone="success" title="Uploaded">
            {uploaded} was stored. It hasn't been analyzed yet.
          </Alert>
        )}
        {Boolean(uploadError) && <ErrorState error={uploadError} />}
      </section>

      {selected && <DocumentPanel key={selected} documentId={selected} onChanged={() => void list.refresh()} />}

      <section className="section" aria-labelledby="docs-heading">
        <h2 id="docs-heading">Your documents</h2>
        {list.state.status === "loading" && <LoadingState label="Loading documents…" />}
        {list.state.status === "error" && <ErrorState error={list.state.error} onRetry={() => void list.run()} />}
        {list.state.status === "success" && list.state.data.items.length === 0 && (
          <EmptyState title="No documents yet">Documents you upload are listed here for 30 days.</EmptyState>
        )}
        {list.state.status === "success" && list.state.data.items.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Document</th>
                  <th scope="col">Uploaded</th>
                  <th scope="col">Scan</th>
                  <th scope="col">Analysis</th>
                </tr>
              </thead>
              <tbody>
                {list.state.data.items.map((d) => (
                  <tr key={d.document_id} aria-current={d.document_id === selected ? "true" : undefined}>
                    <td>
                      <button type="button" className="link-button" onClick={() => setParams({ doc: d.document_id })}>
                        {d.original_filename}
                      </button>
                    </td>
                    <td>{formatDateTime(d.created_at)}</td>
                    <td>{d.scan_status ? <MetaBadge meta={SCAN_STATUS_META[d.scan_status]} /> : <span className="muted">—</span>}</td>
                    <td>{d.latest_job ? <MetaBadge meta={JOB_STATUS_META[d.latest_job.status]} /> : <span className="muted">Not analyzed</span>}</td>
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
