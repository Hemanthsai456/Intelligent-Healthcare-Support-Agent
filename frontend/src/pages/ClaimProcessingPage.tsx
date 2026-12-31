// The simulated insurer's desk. A person makes every decision; the record checks are only facts.
import { useState, type FormEvent } from "react";

import { Button, ErrorState, PageHeader } from "../components/ui";
import { ClaimDeskPage, type ActionProps } from "../features/claims/ClaimDeskPage";
import { PaymentFields } from "../features/claims/PaymentFields";
import { claimOperationsService } from "../services/claim-operations";
import type { ClaimAction, ClaimDecision } from "../types/api";

type FormAction = Exclude<ClaimAction, "START">;
const LABELS: Record<FormAction, string> = { PAY: "Pay", REQUEST_INFORMATION: "Ask for information", DENY: "Deny" };
const REASONS: Record<"REQUEST_INFORMATION" | "DENY", [string, string][]> = {
  REQUEST_INFORMATION: [["PI-01", "Itemized bill"], ["PI-02", "Referral documentation"], ["PI-03", "Something else"]],
  DENY: [
    ["DN-01", "Coverage was not active on the service date"],
    ["DN-02", "Prior authorization was not on file"],
    ["DN-03", "Requested information was not received"],
    ["DN-04", "Service not listed in the plan benefits"],
    ["DN-05", "Duplicate of another claim"],
  ],
};

function DecisionForm({ claim, onChanged }: ActionProps) {
  const [action, setAction] = useState<FormAction | null>(null);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [allowed, setAllowed] = useState(claim.billed_amount ?? "");
  const [share, setShare] = useState("0.00");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (claim.allowed_actions.length === 0) return null;

  const send = async (body: ClaimDecision) => {
    setBusy(true);
    setError(null);
    try {
      onChanged(await claimOperationsService.decide(claim.claim_number, body));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!action) return;
    void send({
      version: claim.version,
      action,
      ...(action === "PAY" ? { allowed_amount: allowed, member_responsibility: share } : { reason_code: reason, message: message.trim() }),
    });
  };
  const choose = (next: FormAction) => {
    setAction(next);
    setReason(next === "PAY" ? "" : REASONS[next][0]![0]);
    setError(null);
  };

  return (
    <section className="claim-block" aria-labelledby="decide-heading">
      <h3 id="decide-heading">Your decision</h3>
      {claim.allowed_actions.includes("START") && (
        <Button busy={busy} onClick={() => void send({ version: claim.version, action: "START" })}>Start processing</Button>
      )}
      <div className="claim-actions">
        {(Object.keys(LABELS) as FormAction[]).filter((a) => claim.allowed_actions.includes(a)).map((a) => (
          <Button key={a} variant={action === a ? "primary" : "secondary"} aria-pressed={action === a} onClick={() => choose(a)}>{LABELS[a]}</Button>
        ))}
      </div>
      {action && (
        <form onSubmit={submit}>
          {action === "PAY" ? (
            <PaymentFields billed={claim.billed_amount} allowed={allowed} share={share} onAllowed={setAllowed} onShare={setShare} />
          ) : (
            <>
              <div className="field">
                <label htmlFor="decision-reason">Reason</label>
                <select id="decision-reason" value={reason} onChange={(e) => setReason(e.target.value)}>
                  {REASONS[action].map(([code, label]) => <option key={code} value={code}>{label}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="decision-message">Message to the provider and the member</label>
                <textarea id="decision-message" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} minLength={5} maxLength={500} required />
              </div>
            </>
          )}
          <Button type="submit" variant={action === "DENY" ? "danger" : "primary"} busy={busy}>
            {{ PAY: "Confirm payment", REQUEST_INFORMATION: "Send request", DENY: "Confirm denial" }[action]}
          </Button>
        </form>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

export function ClaimProcessingPage() {
  return (
    <>
      <PageHeader title="Claim processing" description="Simulated insurer desk: you decide each claim. No real payments are made." />
      <ClaimDeskPage desk="insurer" actions={DecisionForm} emptyHint="New claims appear here when a provider or a member submits them." />
    </>
  );
}
