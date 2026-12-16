// "How this answer was made": the supervisor's structured trace for one answer (IHSA 2.0).
// Everything shown comes from the backend's workflow record, which is built from what actually ran.
import { humanize } from "../lib/format";
import type { Workflow, WorkflowStepStatus } from "../types/api";
import { StatusBadge } from "./ui";

export const SPECIALIST_LABELS: Record<string, string> = {
  supervisor: "Supervisor",
  claims: "Claims specialist",
  benefits: "Benefits specialist",
  policy: "Policy specialist",
  documents: "Document specialist",
  readiness: "Readiness specialist",
  support: "Human support workflow",
  safety: "Safety guardrail",
  guide: "Guide",
};

const STEP_TONE: Record<WorkflowStepStatus, "success" | "info" | "warning" | "danger"> = {
  COMPLETED: "success",
  NO_RESULT: "warning",
  NEEDS_INPUT: "info",
  REFUSED: "warning",
  FAILED: "danger",
};

const STEP_LABEL: Record<WorkflowStepStatus, string> = {
  COMPLETED: "Done",
  NO_RESULT: "Nothing found",
  NEEDS_INPUT: "Needs your input",
  REFUSED: "Not allowed",
  FAILED: "Failed",
};

const CONFIDENCE_TONE = { HIGH: "success", MEDIUM: "info", LOW: "warning" } as const;

export interface WorkflowText {
  title: string;
  confidence: string;
  missing: string;
  next: string;
}

export function WorkflowPanel({ workflow, text }: { workflow: Workflow; text: WorkflowText }) {
  return (
    <details className="workflow-panel">
      <summary>
        {text.title}
        <StatusBadge
          label={`${text.confidence}: ${humanize(workflow.confidence_level)} (${Math.round(workflow.confidence * 100)}%)`}
          tone={CONFIDENCE_TONE[workflow.confidence_level]}
          icon="◎"
        />
      </summary>
      <ol className="workflow-steps" aria-label="Workflow steps">
        {workflow.steps.map((s) => (
          <li key={s.step}>
            <span className="workflow-specialist">{SPECIALIST_LABELS[s.specialist] ?? humanize(s.specialist)}</span>
            <StatusBadge label={STEP_LABEL[s.status]} tone={STEP_TONE[s.status]} icon={s.status === "COMPLETED" ? "✓" : "•"} />
            <span className="small">{s.action}</span>
            {s.duration_ms > 0 && <span className="muted small"> · {s.duration_ms} ms</span>}
          </li>
        ))}
      </ol>
      {workflow.missing_information.length > 0 && (
        <div className="workflow-block">
          <p className="small"><strong>{text.missing}</strong></p>
          <ul className="small">
            {workflow.missing_information.map((m) => <li key={m}>{m}</li>)}
          </ul>
        </div>
      )}
      {workflow.next_steps.length > 0 && (
        <div className="workflow-block">
          <p className="small"><strong>{text.next}</strong></p>
          <ul className="small">
            {workflow.next_steps.map((m) => <li key={m}>{m}</li>)}
          </ul>
        </div>
      )}
      <p className="muted small">
        {workflow.signals.join("; ")}. Confidence describes how clearly the question matched a route, not whether the answer is correct.
      </p>
    </details>
  );
}
