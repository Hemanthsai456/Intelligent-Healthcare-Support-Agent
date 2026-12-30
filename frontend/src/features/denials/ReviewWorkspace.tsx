// Where the assigned support agent reviews a denial notice: the original page beside the extracted details, a check or
// correction for each, a request to the customer, and an explanation in the agent's own words. The backend decides what
// may be saved; every entry is stored next to the original and none can change the insurer's decision.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { Alert, Button, ErrorState, LoadingState } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { isApiError } from "../../lib/errors";
import { formatDateTime, humanize } from "../../lib/format";
import { DownloadButton } from "../../pages/DocumentsPage";
import { denialsService, documentsService } from "../../services";
import type { DenialDetail, DenialField, DenialFinding, DenialReviewState, FieldReviewInput, Language, ReviewTrigger } from "../../types/api";
import { ANSWER_LANGUAGES } from "../chat/chat-i18n";
import { DATE_FIELDS, fieldLabel, itemMeta } from "./denial-text";
import { MetaBadge } from "../../components/status";
import { Findings, HumanExplanations } from "./ReviewResult";

export const TRIGGER_TEXT: Record<ReviewTrigger, string> = {
  REASON_UNCLEAR: "The reason is missing or unclear",
  EXTRACTION_UNRELIABLE: "The document couldn't be read reliably",
  FIELDS_CONFLICT: "Details contradict each other",
  POLICY_NOT_FOUND: "No matching plan policy was found",
  POLICY_CONFLICT: "Policy versions or rules conflict",
  EVIDENCE_OUTDATED: "The policy evidence is out of date",
  CUSTOMER_DISPUTES: "The customer disputes the reason",
  VALIDATION_FAILED: "Part of the automatic explanation failed its checks",
  TRANSLATION_UNCERTAIN: "A translated explanation was worded by the language model",
  PERSON_REQUESTED: "The customer asked for a person",
  DECISION_REQUESTED: "The customer asked for a decision or professional advice",
};

function OriginalNotice({ denial, page, onPage }: { denial: DenialDetail; page: number; onPage: (n: number) => void }) {
  const text = useRequest((signal) => documentsService.text(denial.document_id, signal));
  useEffect(() => {
    void text.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read once per notice
  }, [denial.document_id]);
  const pages = text.state.status === "success" ? text.state.data.pages : [];
  const shown = pages.find((p) => p.page_number === page) ?? pages[0];
  return (
    <section aria-label="Original notice">
      <h4>Original notice</h4>
      <div className="row">
        {pages.length > 1 && pages.map((p) => (
          <button key={p.page_number} type="button" className="chip" aria-pressed={p === shown} onClick={() => onPage(p.page_number)}>Page {p.page_number}</button>
        ))}
        <DownloadButton documentId={denial.document_id} />
      </div>
      {text.state.status === "loading" && <LoadingState label="Reading the notice…" />}
      {text.state.status === "error" && <ErrorState error={text.state.error} onRetry={() => void text.run()} />}
      {shown && (shown.text ? (
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrolling box has to be reachable by keyboard
        <pre className="source-page review-page" tabIndex={0} role="region" aria-label={`Text of page ${shown.page_number}`}>{shown.text}</pre>
      ) : <p className="muted small">No text could be read on this page. Download the original to see it.</p>)}
    </section>
  );
}

type Save = (body: Omit<FieldReviewInput, "case_version" | "job_id">) => Promise<boolean>;

function CorrectForm({ field, page, busy, onSave, onCancel }: { field: DenialField; page: number; busy: boolean; onSave: Save; onCancel: () => void }) {
  const [value, setValue] = useState("");
  const [quote, setQuote] = useState("");
  const [at, setAt] = useState(String(field.source?.page ?? page));
  const [reason, setReason] = useState("");
  const id = `fix-${field.field_name}`;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void onSave({ field_name: field.field_name, kind: "FIELD_CORRECTED", value: value.trim(), source_page: Number(at), source_quote: quote.trim(), reason: reason.trim() }).then((ok) => ok && onCancel());
  };
  return (
    <form className="denial-correct" onSubmit={submit}>
      {(field.field_name === "denial_reason" || field.field_name === "denial_status") && <p className="muted small">This is the insurer's own statement. You can only point to words printed in the notice.</p>}
      <label htmlFor={`${id}-value`} className="small">Correct value</label>
      <input id={`${id}-value`} type={DATE_FIELDS.has(field.field_name) ? "date" : "text"} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} />
      <label htmlFor={`${id}-quote`} className="small">Words in the notice that show it (copy them from the page)</label>
      <textarea id={`${id}-quote`} rows={2} maxLength={1000} value={quote} onChange={(e) => setQuote(e.target.value)} />
      <label htmlFor={`${id}-page`} className="small">Page</label>
      <input id={`${id}-page`} type="number" min={1} max={1000} value={at} onChange={(e) => setAt(e.target.value)} />
      <label htmlFor={`${id}-reason`} className="small">Why it is corrected (the customer sees this)</label>
      <input id={`${id}-reason`} type="text" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="row">
        <Button type="submit" className="btn-sm" busy={busy} disabled={!value.trim() || !quote.trim() || !Number(at) || reason.trim().length < 3}>Save correction</Button>
        <Button type="button" variant="ghost" className="btn-sm" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function ReasonForm({ label, busy, onSave, onCancel }: { label: string; busy: boolean; onSave: (reason: string) => Promise<boolean>; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  return (
    <form className="denial-correct" onSubmit={(e) => { e.preventDefault(); void onSave(reason.trim()).then((ok) => ok && onCancel()); }}>
      <label className="small">{label}
        <input type="text" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="row">
        <Button type="submit" className="btn-sm" busy={busy} disabled={reason.trim().length < 3}>Save</Button>
        <Button type="button" variant="ghost" className="btn-sm" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function FieldCheck({ field, finding, open, canReview, page, busy, onPage, onSave }: {
  field: DenialField; finding?: DenialFinding; open: boolean; canReview: boolean; page: number; busy: boolean; onPage: (n: number) => void; onSave: Save;
}) {
  const [form, setForm] = useState<"correct" | "confirm" | "absent" | null>(null);
  const name = fieldLabel(field.field_name, "en");
  const conflicting = field.conflicting_values.length > 0;
  const found = conflicting || Boolean(field.extracted_value);
  const plain = (kind: "FIELD_CONFIRMED" | "FIELD_NOT_IN_NOTICE", reason?: string) => onSave({ field_name: field.field_name, kind, ...(reason ? { reason } : {}) });
  const sources = conflicting ? field.conflicting_values : field.extracted_value ? [{ value: field.extracted_value, source: field.source }] : [];
  return (
    <li className="denial-field" aria-label={name}>
      <div className="denial-field-head">
        <span className="denial-field-name">{name}{open && <strong> · needs your check</strong>}</span>
        <MetaBadge meta={itemMeta(field.status, "en")} />
      </div>
      {sources.map((v, i) => (
        <p key={i} className="denial-line">
          <span className="denial-value">{v.value}</span>{" "}
          {v.source?.page && <button type="button" className="link-button small" onClick={() => onPage(v.source!.page!)}>page {v.source.page}</button>}
        </p>
      ))}
      {field.message && <p className="muted small denial-line">{field.message}</p>}
      {field.correction && <p className="small denial-line">Entered by the customer: <span className="denial-value">{field.correction.value}</span></p>}
      {finding && (
        <p className="small denial-line">
          <strong>{finding.kind === "FIELD_CORRECTED" ? "Corrected to" : finding.kind === "FIELD_CONFIRMED" ? "Checked" : "Not in the notice"}</strong> {finding.reviewed_value}{" "}
          <span className="muted">· {finding.reviewed_by}, {formatDateTime(finding.reviewed_at)}</span>
        </p>
      )}
      {canReview && !form && (
        <div className="row">
          {found && <button type="button" className="link-button small" aria-label={`Confirm: ${name}`} disabled={busy} onClick={() => (conflicting ? setForm("confirm") : void plain("FIELD_CONFIRMED"))}>Confirm</button>}
          <button type="button" className="link-button small" aria-label={`Correct: ${name}`} onClick={() => setForm("correct")}>Correct</button>
          <button type="button" className="link-button small" aria-label={`Not in the notice: ${name}`} onClick={() => setForm("absent")}>Not in the notice</button>
        </div>
      )}
      {form === "correct" && <CorrectForm field={field} page={page} busy={busy} onSave={onSave} onCancel={() => setForm(null)} />}
      {form === "confirm" && <ReasonForm label="What did you find about the different values?" busy={busy} onSave={(r) => plain("FIELD_CONFIRMED", r)} onCancel={() => setForm(null)} />}
      {form === "absent" && <ReasonForm label="How did you check that it isn't there?" busy={busy} onSave={(r) => plain("FIELD_NOT_IN_NOTICE", r)} onCancel={() => setForm(null)} />}
    </li>
  );
}

function ExplanationForm({ busy, onSave }: { busy: boolean; onSave: (body: { language: Language; text: string; values_confirmed: boolean }) => Promise<string[] | null> }) {
  const [language, setLanguage] = useState<Language>("en");
  const [text, setText] = useState("");
  const [unknown, setUnknown] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void onSave({ language, text: text.trim(), values_confirmed: confirmed }).then((left) => {
      setUnknown(left ?? unknown);
      if (left?.length === 0) {
        setText("");
        setConfirmed(false);
      }
    });
  };
  return (
    <form className="denial-correct" onSubmit={submit}>
      <label htmlFor="human-language" className="small">Language</label>
      <select id="human-language" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
        {ANSWER_LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
      </select>
      <label htmlFor="human-text" className="small">Explanation for the customer</label>
      <textarea id="human-text" rows={5} maxLength={4000} value={text} onChange={(e) => { setText(e.target.value); setUnknown([]); setConfirmed(false); }} />
      <p className="muted small">Say what the documents state. No promises about an appeal, no verdict on the denial, and no medical, legal or payment advice.</p>
      {unknown.length > 0 && (
        <Alert tone="warning" title="Not found in the notice or its evidence">
          <p>{unknown.join(", ")}</p>
          <label className="row"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I checked these and they are right</label>
        </Alert>
      )}
      <div><Button type="submit" busy={busy} disabled={text.trim().length < 20 || (unknown.length > 0 && !confirmed)}>Add explanation</Button></div>
    </form>
  );
}

function RequestForm({ busy, onSave }: { busy: boolean; onSave: (body: { items: { kind: "DOCUMENT" | "INFORMATION"; description: string }[]; note?: string }) => Promise<boolean> }) {
  const [items, setItems] = useState<{ kind: "DOCUMENT" | "INFORMATION"; description: string }[]>([{ kind: "DOCUMENT", description: "" }]);
  const [note, setNote] = useState("");
  const change = (i: number, part: Partial<(typeof items)[number]>) => setItems(items.map((x, n) => (n === i ? { ...x, ...part } : x)));
  const ready = items.every((i) => i.description.trim().length >= 3);
  return (
    <form className="denial-correct" onSubmit={(e) => { e.preventDefault(); void onSave({ items: items.map((i) => ({ ...i, description: i.description.trim() })), ...(note.trim() ? { note: note.trim() } : {}) }); }}>
      {items.map((item, i) => (
        <div key={i} className="row">
          <select aria-label={`Kind of item ${i + 1}`} value={item.kind} onChange={(e) => change(i, { kind: e.target.value as "DOCUMENT" | "INFORMATION" })}>
            <option value="DOCUMENT">Document</option>
            <option value="INFORMATION">Information</option>
          </select>
          <input className="grow" aria-label={`Item ${i + 1}`} type="text" maxLength={200} placeholder="For example: the referral letter" value={item.description} onChange={(e) => change(i, { description: e.target.value })} />
          {items.length > 1 && <Button type="button" variant="ghost" className="btn-sm" aria-label={`Remove item ${i + 1}`} onClick={() => setItems(items.filter((_, n) => n !== i))}>Remove</Button>}
        </div>
      ))}
      {items.length < 10 && <div><Button type="button" variant="ghost" className="btn-sm" onClick={() => setItems([...items, { kind: "DOCUMENT", description: "" }])}>Add another item</Button></div>}
      <label htmlFor="request-note" className="small">Note (optional)</label>
      <input id="request-note" type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      <div><Button type="submit" busy={busy} disabled={!ready}>Send request to the customer</Button></div>
      <p className="muted small">The case waits for the customer until they answer or you resume it.</p>
    </form>
  );
}

const Part = ({ title, children }: { title: string; children: ReactNode }) => (
  <details className="section"><summary>{title}</summary>{children}</details>
);

/** `caseKey` changes with the case, so the review is read again after "Start work". */
export function ReviewWorkspace({ denial, caseKey, onChanged }: { denial: DenialDetail; caseKey: string; onChanged: () => void }) {
  const [review, setReview] = useState<DenialReviewState | null>(null);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const req = useRequest((signal) => denialsService.review(denial.denial_id, signal));
  const load = () => void req.run().then((r) => r && setReview(r));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load per notice and case state
  }, [denial.denial_id, caseKey]);
  if (!review) return req.state.status === "error" ? <ErrorState error={req.state.error} onRetry={load} /> : <LoadingState label="Loading the review…" />;

  const jobId = denial.processing_history[0]?.job_id ?? "";
  const version = review.case_version ?? 0;
  const run = async (what: string, call: () => Promise<DenialReviewState>) => {
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      setReview(await call());
      setSaved(what);
      onChanged();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const saveField: Save = (body) => run("The check was saved next to the original value.", () => denialsService.reviewField(denial.denial_id, { ...body, case_version: version, job_id: jobId }));
  const open = new Set(review.open_points.map((p) => p.field));
  const latest = (name: string) => review.findings.find((f) => f.field_name === name && f.is_current);
  const shown = denial.fields.filter((f) => f.extracted_value || f.conflicting_values.length || f.required || f.correction || latest(f.field_name));
  const rest = denial.fields.filter((f) => !shown.includes(f));
  const row = (f: DenialField) => <FieldCheck key={f.field_name} field={f} finding={latest(f.field_name)} open={open.has(f.field_name)} canReview={review.can_review} page={page} busy={busy} onPage={setPage} onSave={saveField} />;
  const stale = isApiError(error) && error.code === "VERSION_CONFLICT";
  const unknownValues = isApiError(error) && error.code === "VALUES_NOT_IN_SOURCES";

  return (
    <section className="review-workspace" aria-label="Human review">
      <h3>Human review</h3>
      {review.triggers.length > 0 && (
        <>
          <p className="record-title">Why this needs a person</p>
          <ul>{review.triggers.map((x) => <li key={x}>{TRIGGER_TEXT[x]}</li>)}</ul>
        </>
      )}
      {review.open_points.length > 0 ? (
        <Alert tone="info" title="Before this case can be resolved">
          <ul>{review.open_points.map((p) => <li key={p.field}>{p.field === "explanation" ? "Add an explanation for the customer" : `Check: ${fieldLabel(p.field, "en")}`}</li>)}</ul>
        </Alert>
      ) : <Alert tone="success">Everything required has been reviewed. The case can be resolved.</Alert>}
      {!review.can_review && <p className="muted small">{review.case?.status === "ASSIGNED" ? "Choose “Start work” above to begin the review." : `The review can't be changed while the case is ${humanize(review.case?.status ?? "closed").toLowerCase()}.`}</p>}
      <div role="status">{saved && <p className="small">✔ {saved}</p>}</div>
      {Boolean(error) && !unknownValues && (stale
        ? <Alert tone="warning" title="This case changed"><p>Nothing was saved. Load the latest state and try again.</p><Button variant="secondary" onClick={() => { setError(null); load(); onChanged(); }}>Load latest</Button></Alert>
        : <ErrorState error={error} />)}
      <div className="two-col">
        <OriginalNotice denial={denial} page={page} onPage={setPage} />
        <section aria-label="Extracted details">
          <h4>What was read from it</h4>
          <p className="muted small">Your check is saved beside the original. Neither the document nor the insurer's decision changes.</p>
          <ul className="denial-fields">{shown.map(row)}</ul>
          {rest.length > 0 && <Part title={`Details that weren't found (${rest.length})`}><ul className="denial-fields">{rest.map(row)}</ul></Part>}
        </section>
      </div>
      <HumanExplanations review={review} lang="en" />
      {review.can_review && (
        <>
          <Part title="Write an explanation for the customer">
            <ExplanationForm busy={busy} onSave={async (body) => {
              let left: string[] | null = null;
              const ok = await run("The explanation was added. The customer sees that a person wrote it.", async () => {
                try {
                  return await denialsService.writeExplanation(denial.denial_id, { ...body, case_version: version, job_id: jobId });
                } catch (e) {
                  if (isApiError(e) && e.code === "VALUES_NOT_IN_SOURCES") left = e.details.map((d) => d.issue);
                  throw e;
                }
              });
              return ok ? [] : left;
            }} />
          </Part>
          <Part title="Ask the customer for documents or information">
            <RequestForm busy={busy} onSave={(body) => run("The request was sent. The case is waiting for the customer.", () => denialsService.requestInformation(denial.denial_id, { ...body, case_version: version }))} />
          </Part>
        </>
      )}
      {review.information_requests.length > 0 && (
        <Part title={`Requests to the customer (${review.information_requests.length})`}>
          <ul className="record-list small">{review.information_requests.map((r) => <li key={r.entry_id}>{r.items.map((i) => i.description).join("; ")} <span className="muted">· {r.requested_by}, {formatDateTime(r.requested_at)}</span></li>)}</ul>
        </Part>
      )}
      <Findings review={review} lang="en" />
    </section>
  );
}
