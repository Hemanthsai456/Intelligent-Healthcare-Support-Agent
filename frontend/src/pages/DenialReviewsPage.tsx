// Denial notices waiting for a person. Which rows, and how much of each, comes from the backend: before a case is
// assigned to the reader it shows states and categories, not what the notice says.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { MetaBadge } from "../components/status";
import { Button, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { useSession } from "../features/auth/session";
import { CasePanel, CaseStatusBadge } from "../features/cases/CasePanel";
import { DENIAL_TEXT } from "../features/denials/denial-i18n";
import { statusMeta } from "../features/denials/explanation-i18n";
import { TRIGGER_TEXT } from "../features/denials/ReviewWorkspace";
import { useRequest } from "../hooks/useRequest";
import { formatDateTime, humanize } from "../lib/format";
import { denialsService } from "../services";
import type { Meta } from "../features/denials/denial-text";
import type { ReviewQueueRow, ReviewScope } from "../types/api";

const PAGE = 20;
const READING: Record<ReviewQueueRow["extraction_status"], Meta> = {
  NOT_READ: { label: "Not read yet", tone: "neutral", icon: "–" },
  IN_PROGRESS: { label: "Being read", tone: "info", icon: "◐" },
  FAILED: { label: "Couldn't be read", tone: "danger", icon: "✖" },
  PARTLY_READ: { label: "Partly read", tone: "warning", icon: "?" },
  CONFLICTING_VALUES: { label: "Conflicts", tone: "warning", icon: "⚠" },
  DETAILS_MISSING: { label: "Details missing", tone: "warning", icon: "⚠" },
  COMPLETE: { label: "Read", tone: "success", icon: "✔" },
};
const LABEL: Record<ReviewScope, string> = { queue: "Waiting for an agent", assigned: "Assigned to me", all: "Not closed yet" };

export function DenialReviewsPage() {
  const { can } = useSession();
  const isAdmin = can("cases:read:metadata_all");
  const scopes: ReviewScope[] = isAdmin ? ["all"] : ["queue", "assigned"];
  const [params, setParams] = useSearchParams();
  const selected = params.get("case");
  const [scope, setScope] = useState<ReviewScope>(scopes[0]!);
  const [offset, setOffset] = useState(0);
  const queue = useRequest((signal) => denialsService.reviewQueue({ scope, limit: PAGE, offset }, signal));
  useEffect(() => {
    void queue.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload when the list or page changes
  }, [scope, offset]);
  const data = queue.state.status === "success" ? queue.state.data : null;
  return (
    <>
      <PageHeader title="Denial reviews" description="Denial notices whose owners asked for a person, oldest first. You can explain a notice and correct what was read from it. Nobody here can change the insurer's decision." />
      {selected && <CasePanel key={selected} caseId={selected} isAdmin={isAdmin} onChanged={() => void queue.refresh()} onClose={() => setParams({})} />}
      <section className="section" aria-label="Review queue">
        {scopes.length > 1 && (
          <div className="view-tabs" role="tablist" aria-label="Review lists">
            {scopes.map((s) => <button key={s} type="button" role="tab" aria-selected={scope === s} onClick={() => { setScope(s); setOffset(0); }}>{LABEL[s]}</button>)}
          </div>
        )}
        {queue.state.status === "loading" && <LoadingState label="Loading reviews…" />}
        {queue.state.status === "error" && <ErrorState error={queue.state.error} onRetry={() => void queue.run()} />}
        {data?.items.length === 0 && <EmptyState title="Nothing to review">Notices appear here when a customer asks for a person.</EmptyState>}
        {data && data.items.length > 0 && (
          <>
            <div className="table-wrap">
              <table aria-label={LABEL[scope]} className="review-queue">
                <thead><tr>{["Case", "Notice", "Reason in the notice", "Why a person is needed", "Reading", "Evidence and explanation", "Agent", "Dates"].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
                <tbody>
                  {data.items.map((r) => (
                    <tr key={r.case_id} aria-current={r.case_id === selected ? "true" : undefined}>
                      <td><button type="button" className="link-button mono" onClick={() => setParams({ case: r.case_id })}>{r.case_number}</button><br /><CaseStatusBadge status={r.case_status} /></td>
                      <td>
                        {r.notice_type ? DENIAL_TEXT.en.type[r.notice_type] : "Not known yet"}
                        <div className="muted small">Notice <span className="mono" title={r.denial_id}>{r.denial_id.slice(0, 8)}</span></div>
                        <div className="muted small">{r.member_reference ? <>Member <span className="mono">{r.member_reference}</span></> : "Added by a provider"}</div>
                      </td>
                      <td>
                        {r.reason_category && <div>{humanize(r.reason_category)}</div>}
                        {r.original_reason ? <q>{r.original_reason}</q> : <span className="muted small">{r.content_withheld ? "Shown to the assigned agent" : "None could be read"}</span>}
                        {r.appeal_deadline && <div className="small">Appeal deadline printed: {r.appeal_deadline}</div>}
                      </td>
                      <td><ul className="plain-list small">{r.triggers.map((t) => <li key={t}>{TRIGGER_TEXT[t]}</li>)}</ul></td>
                      <td><MetaBadge meta={READING[r.extraction_status]} /></td>
                      <td className="small">
                        <div>{r.evidence_status ? humanize(r.evidence_status) : "Evidence not prepared"}</div>
                        {r.explanation_status ? <MetaBadge meta={statusMeta(r.explanation_status, "en")} /> : <span className="muted">No explanation yet</span>}
                      </td>
                      <td>{r.assigned_to ?? <span className="muted">Nobody yet</span>}</td>
                      <td className="small">{formatDateTime(r.created_at)}<div className="muted">Updated {formatDateTime(r.updated_at)}</div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row">
              <span className="muted small">{offset + 1}–{offset + data.items.length} of {data.total}</span>
              {offset > 0 && <Button variant="secondary" className="btn-sm" onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>}
              {offset + data.items.length < data.total && <Button variant="secondary" className="btn-sm" onClick={() => setOffset(offset + PAGE)}>Next</Button>}
            </div>
          </>
        )}
      </section>
    </>
  );
}
