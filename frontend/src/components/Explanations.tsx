// IHSA 2.0 Phase 10 explainability:
// - AnswerWhy: "Why this answer?" for one assistant answer: how the request was read, the steps that ran, what
//   each knowledge search considered and why each passage was or wasn't used, and the records it read.
// - ItemWhy: "Why this status?" for one checklist item: the rule, when it gives each status, what it found in
//   every submitted document.
// Both load only when opened and show what the backend stored when the result was produced; nothing is re-run.
import { useEffect, useState } from "react";

import { useRequest } from "../hooks/useRequest";
import { formatDateTime, humanize } from "../lib/format";
import { chatService, readinessService } from "../services";
import type { ConsideredPassage, PassageOutcome } from "../types/api";
import { SPECIALIST_LABELS } from "./WorkflowPanel";
import { ErrorState, LoadingState, StatusBadge } from "./ui";

const OUTCOME: Record<PassageOutcome, { label: string; tone: "success" | "info" | "warning" }> = {
  CITED: { label: "Cited", tone: "success" },
  USED: { label: "Read, not cited", tone: "info" },
  SUPERSEDED_VERSION: { label: "Old version", tone: "warning" },
  BELOW_THRESHOLD: { label: "Below threshold", tone: "warning" },
  NOT_NEEDED: { label: "Not needed", tone: "info" },
  OVER_CONTEXT_LIMIT: { label: "Over text limit", tone: "info" },
};

const RECORD_KIND = { CLAIM: "Claim record", PLAN_BENEFITS: "Plan benefits", REQUIREMENTS: "Requirements", UPLOADED_DOCUMENT: "Your document" };

/** Opens and loads on demand, so nothing is requested (or audited) unless the person asks. */
function useOnOpen(load: () => Promise<unknown>, key: string) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (open) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load when opened or when the subject changes
  }, [open, key]);
  return (e: React.SyntheticEvent<HTMLDetailsElement>) => setOpen((e.target as HTMLDetailsElement).open);
}

function Passage({ p }: { p: ConsideredPassage }) {
  const o = OUTCOME[p.outcome];
  return (
    <li>
      <StatusBadge label={p.cited_as ? `${o.label} [${p.cited_as}]` : o.label} tone={o.tone} icon={p.outcome === "CITED" ? "✓" : "•"} />{" "}
      <strong>{p.title}</strong> v{p.version}
      {p.section_heading && <span>, {p.section_heading}</span>}
      {p.page !== null && <span className="muted"> · page {p.page}</span>}
      <span className="muted small"> · similarity {p.similarity.toFixed(2)}</span>
      <br />
      <span className="muted small">{p.outcome_text}</span>
    </li>
  );
}

export function AnswerWhy({ messageId, title = "Why this answer?" }: { messageId: string; title?: string }) {
  const req = useRequest((signal) => chatService.explain(messageId, signal));
  const onToggle = useOnOpen(req.run, messageId);
  const e = req.state.status === "success" ? req.state.data : null;
  return (
    <details className="workflow-panel" onToggle={onToggle}>
      <summary>{title}</summary>
      {req.state.status === "loading" && <LoadingState label="Loading the explanation…" />}
      {req.state.status === "error" && <ErrorState error={req.state.error} onRetry={() => void req.run()} />}
      {e && (
        <div aria-label="Answer explanation" className="small">
          {e.interpretation && (
            <section aria-label="How your question was read">
              <h3 className="record-title">How your question was read</h3>
              <p>
                Read as <strong>{humanize(e.interpretation.intent)}</strong>, handled by {e.interpretation.handled_by.join(", ") || "the supervisor"}.
                Routing confidence {humanize(e.interpretation.confidence_level)} ({Math.round(e.interpretation.confidence * 100)}%).
              </p>
              {e.interpretation.signals.length > 0 && <p className="muted">Signals: {e.interpretation.signals.join("; ")}</p>}
            </section>
          )}
          {e.steps.length > 0 && (
            <section aria-label="Steps that ran">
              <h3 className="record-title">Steps that ran</h3>
              <ol className="workflow-steps">
                {e.steps.map((s) => (
                  <li key={s.step}>
                    <span className="workflow-specialist">{SPECIALIST_LABELS[s.specialist] ?? humanize(s.specialist)}</span> {s.action}
                    {s.tools.length > 0 && <span className="muted"> · {s.tools.map((t) => `${humanize(t.tool_name)}: ${humanize(t.result_status)}`).join(", ")}</span>}
                  </li>
                ))}
              </ol>
            </section>
          )}
          <section aria-label="Document search">
            <h3 className="record-title">Document search</h3>
            {!e.search_recorded && <p className="muted">Search details weren't recorded for this older answer.</p>}
            {e.search_recorded && e.searches.length === 0 && <p className="muted">No document search was needed for this answer.</p>}
            {e.searches.map((s, i) => (
              <div key={i}>
                <p>{s.decision_text}</p>
                <p className="muted">
                  Best match {s.best_similarity.toFixed(2)}, threshold {s.min_relevance.toFixed(2)}, up to {s.top_k} passages used;{" "}
                  {s.candidates_found} candidate passage(s) found.
                  {s.wording_changes.length > 0 && ` Search wording adjusted: ${s.wording_changes.join(", ")}.`}
                </p>
                {s.passages.length > 0 && (
                  <ul className="record-list" aria-label="Passages considered">
                    {s.passages.map((p, j) => (
                      <Passage key={j} p={p} />
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </section>
          {e.records_used.length > 0 && (
            <section aria-label="Records read">
              <h3 className="record-title">Records read</h3>
              <ul className="record-list">
                {e.records_used.map((r) => (
                  <li key={`${r.kind}-${r.label}`}>
                    <span className="badge">{RECORD_KIND[r.kind]}</span> {r.label}
                    {r.detail && <span className="muted"> · {humanize(r.detail)}</span>}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {e.missing_information.length > 0 && (
            <section aria-label="Still missing">
              <h3 className="record-title">Still missing or unclear</h3>
              <ul>
                {e.missing_information.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </section>
          )}
          <ul className="muted" aria-label="Limits of this explanation">
            {e.limits.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
    </details>
  );
}

export function ItemWhy({ checklistId, requirementCode }: { checklistId: string; requirementCode: string }) {
  const req = useRequest((signal) => readinessService.explainItem(checklistId, requirementCode, signal));
  const onToggle = useOnOpen(req.run, `${checklistId}/${requirementCode}`);
  const e = req.state.status === "success" ? req.state.data : null;
  return (
    <details className="small" onToggle={onToggle}>
      <summary>Why this status?</summary>
      {req.state.status === "loading" && <LoadingState label="Loading the explanation…" />}
      {req.state.status === "error" && <ErrorState error={req.state.error} onRetry={() => void req.run()} />}
      {e && (
        <div aria-label={`Explanation for ${e.requirement_code}`}>
          <p>
            <strong>Rule:</strong> {e.rule_text}
          </p>
          <p>
            <strong>Result:</strong> {humanize(e.item_status)}: {e.decision_text}
          </p>
          <p className="muted">When this rule gives each status:</p>
          <ul>
            {Object.entries(e.status_conditions).map(([status, when]) => (
              <li key={status} aria-current={status === e.item_status ? "true" : undefined}>
                {status === e.item_status ? <strong>{humanize(status)}</strong> : humanize(status)}: {when}
              </li>
            ))}
          </ul>
          {e.findings.length > 0 && (
            <>
              <p className="muted">What was found in each document:</p>
              <ul className="record-list" aria-label="Findings per document">
                {e.findings.map((f, i) => (
                  <li key={i}>
                    <StatusBadge label={f.found ? "Found" : "Not found"} tone={f.found ? "success" : "warning"} icon={f.found ? "✓" : "•"} />{" "}
                    {f.original_filename}
                    {f.field_name && <span> · {humanize(f.field_name)}</span>}
                    {f.value && <span className="mono"> = {f.value}</span>}
                    {f.page !== null && <span className="muted"> · page {f.page}</span>}
                    <br />
                    <span className="muted">{f.note}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <p className="muted">
            Rules version {e.rules_version} · checked {formatDateTime(e.created_at)}
          </p>
          <ul className="muted">
            {e.limits.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
    </details>
  );
}
