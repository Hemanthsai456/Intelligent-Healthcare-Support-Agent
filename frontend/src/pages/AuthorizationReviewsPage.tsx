// The simulated insurer's prior authorization desk. A person makes every decision.
import { useState, type FormEvent } from "react";

import { Button, ErrorState, PageHeader, TextField } from "../components/ui";
import { AuthorizationDeskPage, type AuthorizationActionProps } from "../features/claims/AuthorizationDeskPage";
import { useSubmit } from "../hooks/useSubmit";
import { authorizationsService } from "../services/authorizations";
import type { AuthorizationAction, AuthorizationDecision } from "../types/api";

type FormAction = Exclude<AuthorizationAction, "START">;
const LABELS: Record<FormAction, string> = { APPROVE: "Approve", REQUEST_INFORMATION: "Ask for information", DENY: "Deny" };
const CONFIRM: Record<FormAction, string> = { APPROVE: "Confirm approval", REQUEST_INFORMATION: "Send request", DENY: "Confirm denial" };
const REASONS = [
  ["AD-01", "Service not covered by the plan"],
  ["AD-02", "Required documentation was not received"],
  ["AD-03", "The request does not meet the plan's requirements"],
  ["AD-04", "Duplicate of another request"],
] as const;

/** 90 days from the planned date, as a starting value the reviewer can change. */
function suggestedEnd(day: string): string {
  const end = new Date(`${day}T00:00:00Z`);
  end.setUTCDate(end.getUTCDate() + 90);
  return end.toISOString().slice(0, 10);
}

function DecisionForm({ request, onChanged }: AuthorizationActionProps) {
  const [action, setAction] = useState<FormAction | null>(null);
  const [reason, setReason] = useState<string>("AD-01");
  const [message, setMessage] = useState("");
  const [from, setFrom] = useState(request.service_date);
  const [to, setTo] = useState(suggestedEnd(request.service_date));
  const { busy, error, run } = useSubmit();
  if (request.allowed_actions.length === 0) return null;

  const send = (body: AuthorizationDecision) => void run(async () => onChanged(await authorizationsService.decide(request.auth_number, body)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!action) return;
    const note = message.trim();
    send({
      version: request.version,
      action,
      ...(note ? { message: note } : {}),
      ...(action === "DENY" ? { reason_code: reason } : {}),
      ...(action === "APPROVE" ? { valid_from: from, valid_to: to } : {}),
    });
  };

  return (
    <section className="claim-block" aria-labelledby="decide-heading">
      <h3 id="decide-heading">Your decision</h3>
      {request.allowed_actions.includes("START") && (
        <Button busy={busy} onClick={() => send({ version: request.version, action: "START" })}>Start review</Button>
      )}
      <div className="claim-actions">
        {(Object.keys(LABELS) as FormAction[]).filter((a) => request.allowed_actions.includes(a)).map((a) => (
          <Button key={a} variant={action === a ? "primary" : "secondary"} aria-pressed={action === a} onClick={() => setAction(a)}>{LABELS[a]}</Button>
        ))}
      </div>
      {action && (
        <form onSubmit={submit}>
          {action === "APPROVE" && (
            <div className="claim-fields">
              <TextField label="Valid from" type="date" value={from} max={request.service_date} onChange={(e) => setFrom(e.target.value)} required />
              <TextField label="Valid to" type="date" value={to} min={request.service_date} onChange={(e) => setTo(e.target.value)} required />
            </div>
          )}
          {action === "DENY" && (
            <div className="field">
              <label htmlFor="decision-reason">Reason</label>
              <select id="decision-reason" value={reason} onChange={(e) => setReason(e.target.value)}>
                {REASONS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </div>
          )}
          <div className="field">
            <label htmlFor="decision-message">Message to the provider and the member{action === "APPROVE" ? " (optional)" : ""}</label>
            <textarea id="decision-message" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} minLength={5} maxLength={500} required={action !== "APPROVE"} />
          </div>
          <Button type="submit" variant={action === "DENY" ? "danger" : "primary"} busy={busy}>{CONFIRM[action]}</Button>
        </form>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

export function AuthorizationReviewsPage() {
  return (
    <>
      <PageHeader title="Prior authorizations" description="Simulated insurer desk: read the documents, then you decide. Urgent requests come first." />
      <AuthorizationDeskPage desk="insurer" actions={DecisionForm} emptyHint="New requests appear here when a provider sends them." />
    </>
  );
}
