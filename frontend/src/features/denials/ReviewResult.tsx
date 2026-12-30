// What a person found about a notice: requests to the customer, an explanation written by a person, and checked details.
// The same list is shown to the customer and, in English, to the agent.
import { useEffect } from "react";
import { Link } from "react-router-dom";

import { Alert } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { isApiError } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import { denialsService } from "../../services";
import type { DenialReviewState, Language } from "../../types/api";
import { fieldLabel } from "./denial-text";
import { DenialError } from "./parts";
import { REVIEW_TEXT } from "./review-i18n";

export function Findings({ review, lang }: { review: DenialReviewState; lang: Language }) {
  const t = REVIEW_TEXT[lang];
  if (review.findings.length === 0) return null;
  const verb = { FIELD_CORRECTED: t.corrected, FIELD_CONFIRMED: t.confirmed, FIELD_NOT_IN_NOTICE: t.absent };
  return (
    <details className="section small">
      <summary>{t.findings} ({review.findings.length})</summary>
      <ul className="plain-list review-findings">
        {review.findings.map((f) => (
          <li key={f.entry_id}>
            <strong>{fieldLabel(f.field_name, lang)}</strong> · {verb[f.kind]}
            {f.original_value && <div><span className="muted">{t.read}:</span> {f.original_value}</div>}
            {f.reviewed_value && <div><span className="muted">{t.reviewer}:</span> <span className="denial-value">{f.reviewed_value}</span></div>}
            {f.source_quote && <div><q lang="en">{f.source_quote}</q> <span className="muted">({t.page(f.source_page!)}{f.evidence_check === "NOT_MACHINE_READABLE" && `; ${t.notMachine}`})</span></div>}
            {f.reason && <div><span className="muted">{t.why}:</span> {f.reason}</div>}
            <div className="muted">{t.written(f.reviewed_by, formatDateTime(f.reviewed_at))}{!f.is_current && ` · ${t.older}`}</div>
          </li>
        ))}
      </ul>
      <p className="muted">{t.unchanged}</p>
    </details>
  );
}

export function HumanExplanations({ review, lang }: { review: DenialReviewState; lang: Language }) {
  const t = REVIEW_TEXT[lang];
  // The latest one in each language; older ones stay in the record.
  const latest = review.explanations.filter((e, i, all) => all.findIndex((x) => x.language === e.language) === i);
  return (
    <>
      {latest.map((e) => (
        <article key={e.entry_id} className="human-explanation" aria-label={t.label}>
          <p className="small"><span className="human-label">👤 {t.label}</span> <span className="muted">{t.written(e.written_by, formatDateTime(e.written_at))}</span></p>
          <p className="message-text" lang={e.language}>{e.text}</p>
          {e.value_check === "VALUES_CONFIRMED_BY_REVIEWER" && <p className="muted small">{t.unconfirmed}</p>}
          {!e.is_current && <p className="muted small">{t.older}</p>}
        </article>
      ))}
    </>
  );
}

/** For the person who added the notice. Nothing is shown until someone has reviewed it. */
export function ReviewResult({ denialId, lang, refreshKey }: { denialId: string; lang: Language; refreshKey?: string }) {
  const req = useRequest((signal) => denialsService.review(denialId, signal));
  useEffect(() => {
    void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load per notice, and again when its case changes
  }, [denialId, refreshKey]);
  if (req.state.status === "error" && !(isApiError(req.state.error) && req.state.error.status === 404)) return <DenialError error={req.state.error} lang={lang} onRetry={() => void req.run()} />;
  if (req.state.status !== "success") return null;
  const review = req.state.data;
  const t = REVIEW_TEXT[lang];
  const request = review.case?.status === "AWAITING_USER" ? review.information_requests[0] : undefined;
  if (!request && !review.explanations.length && !review.findings.length) return null;
  return (
    <section className="denial-group review-result" aria-label={t.title} lang={lang}>
      <h3>{t.title}</h3>
      <p className="muted small">{t.intro}</p>
      {request && (
        <Alert tone="warning" title={t.asked}>
          <ul>{request.items.map((i, n) => <li key={n}>{i.kind === "DOCUMENT" ? t.document : t.information}: {i.description}</li>)}</ul>
          {request.note && <p>{request.note}</p>}
          <p>{t.answer} <Link to={`/cases?case=${review.case!.case_id}`}>{t.answerLink}</Link></p>
          <p className="muted small">{t.askedBy(request.requested_by, formatDateTime(request.requested_at))}</p>
        </Alert>
      )}
      <HumanExplanations review={review} lang={lang} />
      <Findings review={review} lang={lang} />
    </section>
  );
}
