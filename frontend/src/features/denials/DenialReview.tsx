// What a denial notice states, for its owner (who can correct and confirm it) and, read only, for the support
// agent on a linked case. Quotes are shown as plain text; nothing here explains or judges the denial.
import { useState, type FormEvent, type ReactNode } from "react";

import { MetaBadge } from "../../components/status";
import { Alert, Button, ErrorState } from "../../components/ui";
import { formatDate, formatDateTime } from "../../lib/format";
import { denialsService } from "../../services";
import type { DenialDetail, DenialField, DenialFieldGroup, DenialNoticeType, DenialQuote, DenialSource } from "../../types/api";
import { CONFIRMABLE_TYPES, DATE_FIELDS, GROUP_TEXT, ISSUE_TEXT, ITEM_STATUS_META, NOTICE_TYPE_TEXT, fieldLabel, notFoundFields } from "./denial-text";

const WARNING_TEXT = {
  MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT: "The member number in this notice isn't the one on your account. Check that you uploaded the right document.",
  PAGES_NOT_FULLY_READ: "Some pages couldn't be fully read, so details may be incomplete. A clearer copy may help.",
  TYPE_DIFFERS_FROM_SELECTION: "The notice looks like a different kind of denial from the one you chose. Check the document type below.",
};

function SourceNote({ source, showName }: { source: DenialSource | null; showName?: boolean }) {
  if (!source?.page) return null;
  return (
    <span className="muted small">
      {showName && `${source.filename}, `}page {source.page}
      {source.method === "OCR" && " · read from a scan"}
    </span>
  );
}

function CorrectionForm({ field, busy, onSave, onCancel }: { field: DenialField; busy: boolean; onSave: (value: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState(field.correction?.value ?? field.normalized_value ?? field.extracted_value ?? "");
  const id = `correct-${field.field_name}`;
  const label = `Correct value for ${fieldLabel(field.field_name).toLowerCase()}`;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (value.trim()) onSave(value.trim());
  };
  return (
    <form className="denial-correct" onSubmit={submit}>
      <label htmlFor={id} className="small">
        {label}
      </label>
      {field.field_name === "denial_reason" ? (
        <textarea id={id} rows={3} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} />
      ) : (
        <input id={id} type={DATE_FIELDS.has(field.field_name) ? "date" : "text"} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} />
      )}
      <div className="row">
        <Button type="submit" className="btn-sm" busy={busy} disabled={!value.trim()}>
          Save correction
        </Button>
        <Button variant="ghost" className="btn-sm" onClick={onCancel} type="button">
          Cancel
        </Button>
      </div>
    </form>
  );
}

function FieldRow({ field, onCorrect, busy }: { field: DenialField; onCorrect?: (name: string, value: string) => Promise<boolean>; busy: boolean }) {
  const [editing, setEditing] = useState(false);
  // A date printed in digits is also shown written out, because 12/03 can be read two ways.
  const isDate = field.normalized_value && DATE_FIELDS.has(field.field_name) && /^\d/.test(field.extracted_value ?? "");
  return (
    <li className="denial-field" aria-label={fieldLabel(field.field_name)}>
      <div className="denial-field-head">
        <span className="denial-field-name">{fieldLabel(field.field_name)}</span>
        <MetaBadge meta={ITEM_STATUS_META[field.status]} />
      </div>
      {field.conflicting_values.length > 0 ? (
        <ul className="plain-list">
          {field.conflicting_values.map((v, i) => (
            <li key={i}>
              <span className="denial-value">{v.value}</span> <SourceNote source={v.source} showName />
            </li>
          ))}
        </ul>
      ) : (
        field.extracted_value && (
          <p className="denial-line">
            <span className="denial-value">{field.extracted_value}</span>
            {isDate && field.normalized_value !== field.extracted_value && <span className="muted small"> ({formatDate(field.normalized_value!)})</span>}{" "}
            <SourceNote source={field.source} />
          </p>
        )
      )}
      {(field.issue || field.message) && <p className="muted small denial-line">{field.conflicting_values.length > 0 ? ISSUE_TEXT.CONFLICTING_VALUES : (field.message ?? ISSUE_TEXT[field.issue!])}</p>}
      {field.correction && (
        <p className="small denial-line">
          <strong>Your correction:</strong> <span className="denial-value">{field.correction.value}</span>{" "}
          <span className="muted">
            · {field.correction.corrected_by}, {formatDateTime(field.correction.corrected_at)} · not checked with the insurer
          </span>
        </p>
      )}
      {onCorrect &&
        (editing ? (
          <CorrectionForm field={field} busy={busy} onCancel={() => setEditing(false)} onSave={(value) => void onCorrect(field.field_name, value).then((ok) => ok && setEditing(false))} />
        ) : (
          <button type="button" className="link-button small" aria-label={`Edit ${fieldLabel(field.field_name).toLowerCase()}`} onClick={() => setEditing(true)}>
            Edit
          </button>
        ))}
    </li>
  );
}

function Quotes({ title, items, empty }: { title: string; items: DenialQuote[]; empty?: string }) {
  if (items.length === 0 && !empty) return null;
  return (
    <div className="denial-quotes">
      <p className="record-title">{title}</p>
      {items.length === 0 ? (
        <p className="muted small">{empty}</p>
      ) : (
        <ul className="plain-list">
          {items.map((q, i) => (
            <li key={i}>
              {q.code && <span className="mono">{q.code}: </span>}
              <q>{q.quote}</q> <SourceNote source={q.source} />
              {q.issue && (
                <>
                  {" "}
                  <MetaBadge meta={ITEM_STATUS_META[q.status]} /> <span className="muted small">{ISSUE_TEXT[q.issue]}</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Group({ group, fields, children, ...row }: { group: DenialFieldGroup; fields: DenialField[]; children?: ReactNode; onCorrect?: (n: string, v: string) => Promise<boolean>; busy: boolean }) {
  // Something found, required or corrected is shown; the rest is listed once under "Missing information".
  const shown = fields.filter((f) => f.group === group && f.field_name !== "denial_reason" && (f.issue !== "ABSENT" || f.required || f.correction));
  const reason = group === "DENIAL" ? fields.find((f) => f.field_name === "denial_reason") : undefined;
  return (
    <section className="denial-group" aria-label={GROUP_TEXT[group]}>
      <h3>{GROUP_TEXT[group]}</h3>
      {shown.length > 0 || reason ? (
        <ul className="denial-fields">
          {[...shown, ...(reason ? [reason] : [])].map((f) => (
            <FieldRow key={f.field_name} field={f} {...row} />
          ))}
        </ul>
      ) : (
        !children && <p className="muted small">Nothing was found for this section.</p>
      )}
      {children}
    </section>
  );
}

export function DenialReview({ denial, readOnly = false, onUpdated, actions }: { denial: DenialDetail; readOnly?: boolean; onUpdated?: (d: DenialDetail) => void; actions?: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [chosen, setChosen] = useState<DenialNoticeType | "">("");
  const editable = !readOnly && denial.can_edit;
  const c = denial.classification;
  const jobId = denial.processing_history[0]?.job_id;
  if (!c || !jobId) return null;

  const save = async (body: Parameters<typeof denialsService.details>[1]) => {
    setBusy(true);
    setError(null);
    try {
      onUpdated?.(await denialsService.details(denial.denial_id, body));
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const onCorrect = editable ? (field_name: string, value: string) => save({ job_id: jobId, corrections: [{ field_name, value }] }) : undefined;
  const needsType = !c.confirmed_notice_type && (c.status !== "DETECTED" || c.notice_type === "UNKNOWN_DOCUMENT_TYPE");
  const conflicts = denial.fields.filter((f) => f.issue === "CONFLICTING_VALUES");
  const s = denial.statements;
  const rows = { fields: denial.fields, onCorrect, busy };

  return (
    <>
      {editable && !denial.confirmed_at && (
        <Alert tone="info" title="We have processed your document">
          Please review the information below before continuing. It is copied from the document and hasn't been checked with the insurer.
        </Alert>
      )}
      {denial.warnings.map((w) => (
        <Alert key={w} tone="warning">
          {readOnly && w === "MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT" ? "The member number in this notice isn't the one on the requester's account." : WARNING_TEXT[w]}
        </Alert>
      ))}
      {conflicts.length > 0 && (
        <Alert tone="warning" title="Some details disagree">
          Different values were found for: {conflicts.map((f) => fieldLabel(f.field_name).toLowerCase()).join(", ")}. All of them are kept. A person needs to
          check which one is right.
        </Alert>
      )}
      <p>
        Document type: <strong>{NOTICE_TYPE_TEXT[denial.notice_type ?? c.notice_type]}</strong>{" "}
        <span className="muted small">{c.confirmed_notice_type ? (readOnly ? "chosen by the requester" : "chosen by you") : c.status === "DETECTED" ? "detected from the wording" : "not certain"}</span>
      </p>
      {c.evidence.length > 0 && (
        <details className="section small">
          <summary>Why this type</summary>
          <ul>
            {c.evidence.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </details>
      )}
      <div className="denial-groups">
        <Group group="MEMBER_AND_CLAIM" {...rows} />
        <Group group="DENIAL" {...rows}>
          {s.reasons.length > 1 && <Quotes title="All reasons stated" items={s.reasons} />}
          {s.reasons.length === 1 && s.reasons[0]!.code && <p className="small">Reason code: <span className="mono">{s.reasons[0]!.code}</span></p>}
          <Quotes title="Reason codes without a description" items={s.unmatched_reason_codes} />
        </Group>
        <Group group="POLICY" {...rows} />
        <Group group="REVIEW" {...rows}>
          <Quotes title="How to ask for a review" items={s.appeal_instructions} empty="No review or appeal instructions were found in the notice." />
          <Quotes title="Contact" items={s.contact} />
        </Group>
        <section className="denial-group" aria-label="Missing information">
          <h3>Missing information</h3>
          <Quotes title="Documents the notice says are missing" items={s.missing_documents} />
          <Quotes title="Information the notice asks for" items={s.information_requests} />
          {notFoundFields(denial).length > 0 ? (
            <p className="small">
              <strong>Not found in the document:</strong> {notFoundFields(denial).join(", ")}.
            </p>
          ) : (
            <p className="muted small">Every detail we look for was found.</p>
          )}
          {denial.unreadable_pages.length > 0 && <p className="small">Pages not fully read: {denial.unreadable_pages.join(", ")}.</p>}
        </section>
      </div>
      {editable && (
        <section className="denial-confirm" aria-label="Confirm the details">
          {needsType && (
            <div className="field">
              <label htmlFor="confirm-type">What kind of notice is this?</label>
              <select id="confirm-type" value={chosen} onChange={(e) => setChosen(e.target.value as DenialNoticeType | "")}>
                <option value="">Choose…</option>
                {CONFIRMABLE_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {NOTICE_TYPE_TEXT[t]}
                  </option>
                ))}
              </select>
            </div>
          )}
          {Boolean(error) && <ErrorState error={error} />}
          <div className="row">
            {denial.confirmed_at ? (
              <p className="small denial-line">✔ You confirmed these details on {formatDateTime(denial.confirmed_at)}.</p>
            ) : (
              <Button busy={busy} disabled={needsType && !chosen} onClick={() => void save({ job_id: jobId, confirm: true, ...(chosen ? { notice_type: chosen } : {}) })}>
                Confirm these details
              </Button>
            )}
            {actions}
          </div>
        </section>
      )}
    </>
  );
}
