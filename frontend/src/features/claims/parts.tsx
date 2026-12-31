// Pieces shared by the provider, claims processor and member screens for claims and authorizations.
import { formatDate, formatDateTime } from "../../lib/format";
import type { AppealEvent, AppealEventType, AuthorizationEvent, AuthorizationEventType, ClaimAmounts, ClaimChange, ClaimEvent, ClaimEventType, RecordCheck } from "../../types/api";

const CLAIM_EVENT_TEXT: Record<ClaimEventType, (submitter: string) => string> = {
  SUBMITTED: (who) => `${who} submitted the claim`,
  STARTED: () => "Insurer started processing",
  INFORMATION_REQUESTED: () => "Insurer asked for more information",
  INFORMATION_PROVIDED: (who) => `${who} sent the information`,
  PAID: () => "Insurer paid the claim",
  DENIED: () => "Insurer denied the claim",
  APPEAL_OVERTURNED: () => "Insurer paid the claim after an appeal",
  CORRECTED: (who) => `${who} corrected the claim`,
  CANCELLED: (who) => `${who} cancelled the claim`,
};
const FIELD_LABELS: Record<ClaimChange["field"], string> = {
  service_date: "Service date",
  service_name: "Service",
  care_provider_name: "Provider",
  billed_amount: "Amount",
  prior_auth_number: "Prior authorization",
};
const APPEAL_EVENT_TEXT: Record<AppealEventType, (filer: string) => string> = {
  SUBMITTED: (filer) => `${filer} filed the appeal`,
  STARTED: () => "Insurer started the review",
  INFORMATION_REQUESTED: () => "Insurer asked for more information",
  INFORMATION_PROVIDED: (filer) => `${filer} sent the information`,
  OVERTURNED: () => "Insurer overturned the denial",
  UPHELD: () => "Insurer kept the denial",
  WITHDRAWN: (filer) => `${filer} withdrew the appeal`,
};
const AUTHORIZATION_EVENT_TEXT: Record<AuthorizationEventType, string> = {
  SUBMITTED: "Provider sent the request",
  STARTED: "Insurer started the review",
  INFORMATION_REQUESTED: "Insurer asked for more information",
  INFORMATION_PROVIDED: "Provider sent the information",
  APPROVED: "Insurer approved the request",
  DENIED: "Insurer denied the request",
  CANCELLED: "Provider cancelled the request",
};

export const money = (value: string | null) =>
  value === null ? "Not recorded" : Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });

export const validity = (a: { valid_from: string | null; valid_to: string | null }) =>
  a.valid_from && a.valid_to ? `${formatDate(a.valid_from)} to ${formatDate(a.valid_to)}` : "Not approved";

const changed = (field: ClaimChange["field"], value: string | null) =>
  value === null ? "none" : field === "billed_amount" ? money(value) : field === "service_date" ? formatDate(value) : value;

function Timeline({ label, steps }: { label: string; steps: { text: string; note: string | null; at: string; changes?: ClaimChange[] }[] }) {
  return (
    <ol className="claim-steps" aria-label={label}>
      {steps.map((s) => (
        <li key={`${s.text}-${s.at}`}>
          <strong>{s.text}</strong>
          <span className="muted small"> · {formatDateTime(s.at)}</span>
          {s.changes?.map((c) => (
            <p key={c.field} className="claim-note">{FIELD_LABELS[c.field]}: {changed(c.field, c.before)} → {changed(c.field, c.after)}</p>
          ))}
          {s.note && <p className="claim-note">{s.note}</p>}
        </li>
      ))}
    </ol>
  );
}

/** `reader` MEMBER: the member reads their own steps as "You …". */
export function ClaimTimeline({ events, reader }: { events: ClaimEvent[]; reader?: "MEMBER" }) {
  if (events.length === 0) return <p className="muted small">No steps were recorded for this older demo claim.</p>;
  return <Timeline label="Claim history" steps={events.map((e) => ({
    text: CLAIM_EVENT_TEXT[e.event_type](e.actor === "MEMBER" ? (reader === "MEMBER" ? "You" : "Member") : "Provider"),
    note: e.note, at: e.created_at, changes: e.changes,
  }))} />;
}

export function AuthorizationTimeline({ events }: { events: AuthorizationEvent[] }) {
  return <Timeline label="Request history" steps={events.map((e) => ({ text: AUTHORIZATION_EVENT_TEXT[e.event_type], note: e.note, at: e.created_at }))} />;
}

export function AppealTimeline({ events }: { events: AppealEvent[] }) {
  return (
    <Timeline label="Appeal history" steps={events.map((e) => ({
      text: APPEAL_EVENT_TEXT[e.event_type](e.actor === "MEMBER" ? "Member" : "Clinic"), note: e.note, at: e.created_at,
    }))} />
  );
}

/** Only the insurer receives checks; for everyone else the list is empty. */
export function RecordChecks({ checks, noun }: { checks: RecordCheck[]; noun: string }) {
  if (checks.length === 0) return null;
  return (
    <section aria-labelledby="checks-heading" className="section claim-block">
      <h3 id="checks-heading">Record checks</h3>
      <p className="muted small">Facts from the records. They don't decide the {noun}; you do.</p>
      <ul className="claim-checks">
        {checks.map((c) => (
          <li key={c.label}>
            <span aria-hidden="true">{c.passed ? "✔" : "⚠"}</span>{" "}
            <strong>{c.label}:</strong> <span className="sr-only">{c.passed ? "OK." : "Needs attention."}</span> {c.detail}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function PaymentFacts({ amounts }: { amounts: ClaimAmounts }) {
  if (amounts.allowed === null) return null;
  return (
    <dl className="facts" aria-label="Payment">
      <div><dt>Billed</dt><dd>{money(amounts.billed)}</dd></div>
      <div><dt>Allowed by the plan</dt><dd>{money(amounts.allowed)}</dd></div>
      <div><dt>Plan paid</dt><dd>{money(amounts.plan_paid)}</dd></div>
      <div><dt>Member's share</dt><dd>{money(amounts.member_responsibility)}</dd></div>
    </dl>
  );
}
