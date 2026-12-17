// IHSA 2.0 Phase 9 staff aids inside the case panel:
// - HandoffSummary: a summary built only from stored records, for the assigned agent. Every statement shows its
//   source (record kind, reference, time, page, quoted text), so nothing has to be taken on trust.
// - SimilarCases: possibly related cases among those the viewer can already see, with the reasons for each.
//   They are for review only: nothing is merged, linked or decided.
import { useEffect, useState } from "react";

import { Alert, ErrorState, LoadingState } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { formatDateTime, humanize } from "../../lib/format";
import { supportCasesService } from "../../services";
import type { HandoffSource, HandoffSourceKind } from "../../types/api";

const KIND: Record<HandoffSourceKind, string> = {
  CASE: "Case record",
  CASE_EVENT: "Case history",
  MESSAGE: "Conversation",
  CITATION: "Cited document",
  TOOL: "Lookup",
  CLAIM: "Claim record",
  CHECKLIST: "Readiness checklist",
  CHECKLIST_ITEM: "Checklist item",
  DOCUMENT: "Uploaded document",
};

function Source({ s }: { s: HandoffSource }) {
  return (
    <li>
      <span className="badge">{KIND[s.kind]}</span> {s.label}
      {s.at && <span className="muted"> · {formatDateTime(s.at)}</span>}
      {s.page !== null && <span className="muted"> · page {s.page}</span>}
      {s.quote && <blockquote className="small">{s.quote}</blockquote>}
    </li>
  );
}

/** Loads only when opened, so an agent who doesn't need it causes no request (or audit row). */
export function HandoffSummary({ caseId }: { caseId: string }) {
  const [open, setOpen] = useState(false);
  const req = useRequest((signal) => supportCasesService.handoff(caseId, signal));
  useEffect(() => {
    if (open) void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load when opened or when another case is shown
  }, [open, caseId]);

  return (
    <details className="section" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>Handoff summary (from records, with sources)</summary>
      {req.state.status === "loading" && <LoadingState label="Building the summary…" />}
      {req.state.status === "error" && <ErrorState error={req.state.error} onRetry={() => void req.run()} />}
      {req.state.status === "success" && (
        <div aria-label="Handoff summary">
          <p className="muted small">{req.state.data.disclaimer}</p>
          {req.state.data.sections.map((sec) => (
            <section key={sec.key} aria-label={sec.heading}>
              <h3 className="record-title">{sec.heading}</h3>
              <ul className="record-list">
                {sec.statements.map((st, i) => (
                  <li key={i}>
                    <span className="message-text">{st.text}</span>
                    <details>
                      <summary className="small">
                        {st.sources.length === 1 ? "Source" : `Sources (${st.sources.length})`}
                      </summary>
                      <ul className="record-list small">
                        {st.sources.map((s, j) => (
                          <Source key={j} s={s} />
                        ))}
                      </ul>
                    </details>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          <p className="muted small">Built {formatDateTime(req.state.data.generated_at)} from stored records.</p>
        </div>
      )}
    </details>
  );
}

export function SimilarCases({ caseId }: { caseId: string }) {
  const [open, setOpen] = useState(false);
  const req = useRequest((signal) => supportCasesService.similar(caseId, signal));
  useEffect(() => {
    if (open) void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load when opened or when another case is shown
  }, [open, caseId]);

  return (
    <details className="section" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>Possibly related cases</summary>
      {req.state.status === "loading" && <LoadingState label="Looking for related cases…" />}
      {req.state.status === "error" && <ErrorState error={req.state.error} onRetry={() => void req.run()} />}
      {req.state.status === "success" && (
        <div aria-label="Possibly related cases">
          <Alert tone="info" title="For review only">
            {req.state.data.note}
          </Alert>
          {req.state.data.items.length === 0 ? (
            <p className="muted small">
              No case you can see looks closely related ({req.state.data.candidates_considered} compared).
            </p>
          ) : (
            <ul className="record-list">
              {req.state.data.items.map((s) => (
                <li key={s.case_number}>
                  <strong className="mono">{s.case_number}</strong>{" "}
                  <span className="muted">
                    {humanize(s.category)} · {humanize(s.status)} · {formatDateTime(s.created_at)} · score{" "}
                    {s.score.toFixed(2)}
                  </span>
                  <p className="small message-text">{s.summary_preview}</p>
                  <p className="small muted">Why: {s.reasons.join("; ")}</p>
                </li>
              ))}
            </ul>
          )}
          <p className="muted small">
            Compared with {req.state.data.candidates_considered} case(s) you can already see. Method:{" "}
            {req.state.data.method}.
          </p>
        </div>
      )}
    </details>
  );
}
