// The simulated insurer's appeal desk. The person who denied the claim can read the appeal but not decide it.
import { useState, type FormEvent } from "react";

import { APPEAL_STATUS_META, CLAIM_STATUS_META, MetaBadge } from "../components/status";
import { Alert, Button, ErrorState, PageHeader } from "../components/ui";
import { AttachedDocuments } from "../features/claims/attachments";
import { DeskPage, type DeskSource } from "../features/claims/DeskPage";
import { AppealTimeline, ClaimTimeline, money, RecordChecks } from "../features/claims/parts";
import { PaymentFields } from "../features/claims/PaymentFields";
import { useSubmit } from "../hooks/useSubmit";
import { formatDate } from "../lib/format";
import { appealsService } from "../services/appeals";
import type { Appeal, AppealAction, AppealDecision, AppealDetail, AppealStatus } from "../types/api";

const SOURCE: DeskSource<Appeal, AppealDetail> = {
  title: "Appeals",
  noun: "appeal",
  filters: [
    { value: "open", label: "Open appeals", statuses: ["SUBMITTED", "IN_REVIEW", "PENDING_INFORMATION"] },
    { value: "done", label: "Decided", statuses: ["OVERTURNED", "UPHELD"] },
    { value: "all", label: "All appeals", statuses: [] },
  ],
  list: (statuses, signal) => appealsService.reviews(statuses as AppealStatus[], signal),
  get: (number, signal) => appealsService.review(number, signal),
  number: (a) => a.appeal_number,
  version: (a) => a.version,
  meta: (a) => APPEAL_STATUS_META[a.status],
  line: (a) => `${a.claim_number} · filed by the ${a.filed_by === "MEMBER" ? "member" : "clinic"} · ${a.service_name ?? "Service not recorded"}`,
};

type FormAction = Exclude<AppealAction, "START">;
const LABELS: Record<FormAction, string> = { OVERTURN: "Overturn and pay", REQUEST_INFORMATION: "Ask for information", UPHOLD: "Keep the denial" };
const CONFIRM: Record<FormAction, string> = { OVERTURN: "Confirm payment", REQUEST_INFORMATION: "Send request", UPHOLD: "Confirm the denial" };

function DecisionForm({ appeal, onChanged }: { appeal: AppealDetail; onChanged: (appeal: AppealDetail) => void }) {
  const billed = appeal.claim?.billed_amount ?? null;
  const [action, setAction] = useState<FormAction | null>(null);
  const [message, setMessage] = useState("");
  const [allowed, setAllowed] = useState(billed ?? "");
  const [share, setShare] = useState("0.00");
  const { busy, error, run } = useSubmit();
  if (appeal.notice) return <Alert tone="info">{appeal.notice}</Alert>;
  if (appeal.allowed_actions.length === 0) return null;

  const send = (body: AppealDecision) => void run(async () => onChanged(await appealsService.decide(appeal.appeal_number, body)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!action) return;
    send({ version: appeal.version, action, message: message.trim(), ...(action === "OVERTURN" ? { allowed_amount: allowed, member_responsibility: share } : {}) });
  };
  return (
    <section className="claim-block" aria-labelledby="decide-heading">
      <h3 id="decide-heading">Your decision</h3>
      {appeal.allowed_actions.includes("START") && (
        <Button busy={busy} onClick={() => send({ version: appeal.version, action: "START" })}>Start review</Button>
      )}
      <div className="claim-actions">
        {(Object.keys(LABELS) as FormAction[]).filter((a) => appeal.allowed_actions.includes(a)).map((a) => (
          <Button key={a} variant={action === a ? "primary" : "secondary"} aria-pressed={action === a} onClick={() => setAction(a)}>{LABELS[a]}</Button>
        ))}
      </div>
      {action && (
        <form onSubmit={submit}>
          {action === "OVERTURN" && <PaymentFields billed={billed} allowed={allowed} share={share} onAllowed={setAllowed} onShare={setShare} />}
          <div className="field">
            <label htmlFor="decision-message">Message to the member and the provider</label>
            <textarea id="decision-message" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} minLength={5} maxLength={500} required />
          </div>
          <Button type="submit" variant={action === "UPHOLD" ? "danger" : "primary"} busy={busy}>{CONFIRM[action]}</Button>
        </form>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

export function AppealReviewsPage() {
  return (
    <>
      <PageHeader title="Appeals" description="Simulated insurer desk: denied claims to look at again. The person who denied a claim can't decide its appeal." />
      <DeskPage source={SOURCE} emptyHint="Appeals appear here when a member or a clinic files one.">
        {(a, updated, onChanged) => (
          <article className="card" aria-labelledby="desk-appeal">
            <div className="card-head">
              <h2 id="desk-appeal" className="mono">{a.appeal_number}</h2>
              <MetaBadge meta={APPEAL_STATUS_META[a.status]} />
            </div>
            {updated && <p role="status" className="small">Saved. The member and the provider can see this now.</p>}
            <p>{a.status_description}</p>
            <dl className="facts">
              <div><dt>Claim</dt><dd className="mono">{a.claim_number}</dd></div>
              <div><dt>Member</dt><dd className="mono">{a.member_number}</dd></div>
              <div><dt>Provider</dt><dd>{a.provider_name ?? "Not recorded"}</dd></div>
              <div><dt>Service</dt><dd>{a.service_name ?? "Not recorded"}</dd></div>
              <div><dt>Service date</dt><dd>{formatDate(a.service_date)}</dd></div>
              <div><dt>Billed</dt><dd>{money(a.claim?.billed_amount ?? null)}</dd></div>
              <div><dt>Why it was denied</dt><dd>{a.denial_description ?? "Not recorded"}</dd></div>
            </dl>
            <section className="claim-block" aria-labelledby="reason-heading">
              <h3 id="reason-heading">Why the {a.filed_by === "MEMBER" ? "member" : "clinic"} disagrees</h3>
              <p className="claim-note">{a.reason}</p>
            </section>
            <AttachedDocuments documents={a.documents} title="Files sent with the appeal" />
            {a.claim && <AttachedDocuments documents={a.claim.documents} title="Files on the claim" />}
            {a.claim && <RecordChecks checks={a.claim.checks} noun="appeal" />}
            <DecisionForm key={`${a.appeal_number}-${a.version}`} appeal={a} onChanged={onChanged} />
            <section aria-labelledby="history-heading" className="claim-block">
              <h3 id="history-heading">Appeal history</h3>
              <AppealTimeline events={a.events} />
            </section>
            {a.claim && (
              <section aria-labelledby="claim-history-heading" className="claim-block">
                <h3 id="claim-history-heading">Claim history <MetaBadge meta={CLAIM_STATUS_META[a.claim.status]} /></h3>
                <ClaimTimeline events={a.claim.events} />
              </section>
            )}
          </article>
        )}
      </DeskPage>
    </>
  );
}
