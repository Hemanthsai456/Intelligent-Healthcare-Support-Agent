// What a denial notice states, for its owner (who can correct and confirm it) and, read only, for the support
// agent on a linked case. Quotes are shown as plain text; nothing here explains or judges the denial.
import { useState, type FormEvent, type ReactNode } from "react";

import { MetaBadge } from "../../components/status";
import { Alert, Button } from "../../components/ui";
import { formatDate, formatDateTime } from "../../lib/format";
import { denialsService } from "../../services";
import type { DenialDetail, DenialField, DenialFieldGroup, DenialNoticeType, DenialQuote, DenialSource, Language } from "../../types/api";
import { DENIAL_TEXT } from "./denial-i18n";
import { useDenialLanguage } from "./denial-language";
import { CONFIRMABLE_TYPES, DATE_FIELDS, fieldLabel, itemMeta, notFoundFields } from "./denial-text";
import { DenialError } from "./parts";

function SourceNote({ source, showName, lang }: { source: DenialSource | null; showName?: boolean; lang: Language }) {
  if (!source?.page) return null;
  return (
    <span className="muted small">
      {showName && `${source.filename}, `}{DENIAL_TEXT[lang].page(source.page)}
      {source.method === "OCR" && ` · ${DENIAL_TEXT[lang].fromScan}`}
    </span>
  );
}

function CorrectionForm({ field, lang, busy, onSave, onCancel }: { field: DenialField; lang: Language; busy: boolean; onSave: (value: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState(field.correction?.value ?? field.normalized_value ?? field.extracted_value ?? "");
  const id = `correct-${field.field_name}`;
  const t = DENIAL_TEXT[lang];
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (value.trim()) onSave(value.trim());
  };
  return (
    <form className="denial-correct" onSubmit={submit}>
      <label htmlFor={id} className="small">
        {t.correctValue(fieldLabel(field.field_name, lang))}
      </label>
      {field.field_name === "denial_reason" ? (
        <textarea id={id} rows={3} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} />
      ) : (
        <input id={id} type={DATE_FIELDS.has(field.field_name) ? "date" : "text"} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} />
      )}
      <div className="row">
        <Button type="submit" className="btn-sm" busy={busy} disabled={!value.trim()}>
          {t.saveCorrection}
        </Button>
        <Button variant="ghost" className="btn-sm" onClick={onCancel} type="button">
          {t.cancel}
        </Button>
      </div>
    </form>
  );
}

function FieldRow({ field, lang, onCorrect, busy }: { field: DenialField; lang: Language; onCorrect?: (name: string, value: string) => Promise<boolean>; busy: boolean }) {
  const t = DENIAL_TEXT[lang];
  const name = fieldLabel(field.field_name, lang);
  const [editing, setEditing] = useState(false);
  // A date printed in digits is also shown written out, because 12/03 can be read two ways.
  const isDate = field.normalized_value && DATE_FIELDS.has(field.field_name) && /^\d/.test(field.extracted_value ?? "");
  return (
    <li className="denial-field" aria-label={name}>
      <div className="denial-field-head">
        <span className="denial-field-name">{name}</span>
        <MetaBadge meta={itemMeta(field.status, lang)} />
      </div>
      {field.conflicting_values.length > 0 ? (
        <ul className="plain-list">
          {field.conflicting_values.map((v, i) => (
            <li key={i}>
              <span className="denial-value">{v.value}</span> <SourceNote source={v.source} showName lang={lang} />
            </li>
          ))}
        </ul>
      ) : (
        field.extracted_value && (
          <p className="denial-line">
            <span className="denial-value">{field.extracted_value}</span>
            {isDate && field.normalized_value !== field.extracted_value && <span className="muted small"> ({formatDate(field.normalized_value!)})</span>}{" "}
            <SourceNote source={field.source} lang={lang} />
          </p>
        )
      )}
      {(field.issue || field.message) && <p className="muted small denial-line">{field.conflicting_values.length > 0 ? t.issue.CONFLICTING_VALUES : field.issue && (lang !== "en" || !field.message) ? t.issue[field.issue] : field.message}</p>}
      {field.correction && (
        <p className="small denial-line">
          <strong>{t.yourCorrection}</strong> <span className="denial-value">{field.correction.value}</span>{" "}
          <span className="muted">
            · {field.correction.corrected_by}, {formatDateTime(field.correction.corrected_at)} · {t.notChecked}
          </span>
        </p>
      )}
      {onCorrect &&
        (editing ? (
          <CorrectionForm field={field} lang={lang} busy={busy} onCancel={() => setEditing(false)} onSave={(value) => void onCorrect(field.field_name, value).then((ok) => ok && setEditing(false))} />
        ) : (
          <button type="button" className="link-button small" aria-label={t.editField(name)} onClick={() => setEditing(true)}>
            {t.edit}
          </button>
        ))}
    </li>
  );
}

function Quotes({ title, items, empty, lang }: { title: string; items: DenialQuote[]; empty?: string; lang: Language }) {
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
              <q>{q.quote}</q> <SourceNote source={q.source} lang={lang} />
              {q.issue && (
                <>
                  {" "}
                  <MetaBadge meta={itemMeta(q.status, lang)} /> <span className="muted small">{DENIAL_TEXT[lang].issue[q.issue]}</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Group({ group, fields, children, ...row }: { group: DenialFieldGroup; fields: DenialField[]; lang: Language; children?: ReactNode; onCorrect?: (n: string, v: string) => Promise<boolean>; busy: boolean }) {
  // Something found, required or corrected is shown; the rest is listed once under "Missing information".
  const shown = fields.filter((f) => f.group === group && f.field_name !== "denial_reason" && (f.issue !== "ABSENT" || f.required || f.correction));
  const reason = group === "DENIAL" ? fields.find((f) => f.field_name === "denial_reason") : undefined;
  const t = DENIAL_TEXT[row.lang];
  return (
    <section className="denial-group" aria-label={t.group[group]}>
      <h3>{t.group[group]}</h3>
      {shown.length > 0 || reason ? (
        <ul className="denial-fields">
          {[...shown, ...(reason ? [reason] : [])].map((f) => (
            <FieldRow key={f.field_name} field={f} {...row} />
          ))}
        </ul>
      ) : (
        !children && <p className="muted small">{t.nothingFound}</p>
      )}
      {children}
    </section>
  );
}

export function DenialReview({ denial, readOnly = false, onUpdated, actions }: { denial: DenialDetail; readOnly?: boolean; onUpdated?: (d: DenialDetail) => void; actions?: ReactNode }) {
  // A support agent works in English; the person who added the notice chooses.
  const chosenLang = useDenialLanguage();
  const lang: Language = readOnly ? "en" : chosenLang;
  const t = DENIAL_TEXT[lang];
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
  const rows = { fields: denial.fields, onCorrect, busy, lang };
  const notFound = notFoundFields(denial, lang);

  return (
    <>
      {editable && !denial.confirmed_at && (
        <Alert tone="info" title={t.processedTitle}>
          {t.processed}
        </Alert>
      )}
      {denial.warnings.map((w) => (
        <Alert key={w} tone="warning">
          {readOnly && w === "MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT" ? "The member number in this notice isn't the one on the requester's account." : t.warnings[w]}
        </Alert>
      ))}
      {conflicts.length > 0 && (
        <Alert tone="warning" title={t.conflictTitle}>
          {t.conflict(conflicts.map((f) => fieldLabel(f.field_name, lang).toLowerCase()).join(", "))}
        </Alert>
      )}
      <p>
        {t.docType}: <strong>{t.type[denial.notice_type ?? c.notice_type]}</strong>{" "}
        <span className="muted small">{c.confirmed_notice_type ? (readOnly ? "chosen by the requester" : t.chosenByYou) : c.status === "DETECTED" ? t.detected : t.notCertain}</span>
      </p>
      {c.evidence.length > 0 && (
        <details className="section small">
          <summary>{t.whyType}</summary>
          <ul lang="en">
            {c.evidence.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </details>
      )}
      <div className="denial-groups">
        <Group group="MEMBER_AND_CLAIM" {...rows} />
        <Group group="DENIAL" {...rows}>
          {s.reasons.length > 1 && <Quotes lang={lang} title={t.allReasons} items={s.reasons} />}
          {s.reasons.length === 1 && s.reasons[0]!.code && <p className="small">{t.reasonCode}: <span className="mono">{s.reasons[0]!.code}</span></p>}
          <Quotes lang={lang} title={t.codesOnly} items={s.unmatched_reason_codes} />
        </Group>
        <Group group="POLICY" {...rows} />
        <Group group="REVIEW" {...rows}>
          <Quotes lang={lang} title={t.howToReview} items={s.appeal_instructions} empty={t.noReview} />
          <Quotes lang={lang} title={t.contact} items={s.contact} />
        </Group>
        <section className="denial-group" aria-label={t.missingTitle}>
          <h3>{t.missingTitle}</h3>
          <Quotes lang={lang} title={t.missingDocs} items={s.missing_documents} />
          <Quotes lang={lang} title={t.infoAsked} items={s.information_requests} />
          {notFound.length > 0 ? (
            <p className="small">
              <strong>{t.notFound}</strong> {notFound.join(", ")}.
            </p>
          ) : (
            <p className="muted small">{t.allFound}</p>
          )}
          {denial.unreadable_pages.length > 0 && <p className="small">{t.pagesNotRead(denial.unreadable_pages.join(", "))}</p>}
        </section>
      </div>
      {editable && (
        <section className="denial-confirm" aria-label={t.confirmLabel}>
          {needsType && (
            <div className="field">
              <label htmlFor="confirm-type">{t.whichKind}</label>
              <select id="confirm-type" value={chosen} onChange={(e) => setChosen(e.target.value as DenialNoticeType | "")}>
                <option value="">{t.pick}</option>
                {CONFIRMABLE_TYPES.map((k) => (
                  <option key={k} value={k}>
                    {t.type[k]}
                  </option>
                ))}
              </select>
            </div>
          )}
          {Boolean(error) && <DenialError error={error} lang={lang} />}
          {!denial.confirmed_at && <p className="muted small">{t.confirmFirst}</p>}
          <div className="row">
            {denial.confirmed_at ? (
              <p className="small denial-line">✔ {t.confirmedOn(formatDateTime(denial.confirmed_at))}</p>
            ) : (
              <Button busy={busy} disabled={needsType && !chosen} onClick={() => void save({ job_id: jobId, confirm: true, ...(chosen ? { notice_type: chosen } : {}) })}>
                {t.confirm}
              </Button>
            )}
            {actions}
          </div>
        </section>
      )}
    </>
  );
}
