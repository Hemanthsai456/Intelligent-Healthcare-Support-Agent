// Claims on the shared desk screen. The page passes in what its role can do.
import type { ReactNode } from "react";

import { CLAIM_STATUS_META, MetaBadge } from "../../components/status";
import { formatDate } from "../../lib/format";
import { claimOperationsService, type ClaimDesk } from "../../services/claim-operations";
import type { ClaimStatus, StaffClaim, StaffClaimDetail } from "../../types/api";
import { AttachedDocuments } from "./attachments";
import { ClaimAppeal } from "./ClaimAppeal";
import { DeskPage, type DeskSource } from "./DeskPage";
import { ClaimTimeline, money, PaymentFacts, RecordChecks } from "./parts";
import { DeskClaimPdf } from "./RecordsPdf";

const source = (desk: ClaimDesk): DeskSource<StaffClaim, StaffClaimDetail> => ({
  title: "Claims",
  noun: "claim",
  filters: [
    { value: "open", label: "Open claims", statuses: ["RECEIVED", "UNDER_PROCESSING", "PENDING_INFORMATION"] },
    { value: "PENDING_INFORMATION", label: "Pending information", statuses: ["PENDING_INFORMATION"] },
    { value: "done", label: "Finished claims", statuses: ["PROCESSED_PAID", "PROCESSED_DENIED", "CANCELLED"] },
    { value: "all", label: "All claims", statuses: [] },
  ],
  list: (statuses, signal) => claimOperationsService.list(desk, statuses as ClaimStatus[], signal),
  get: (number, signal) => claimOperationsService.get(desk, number, signal),
  number: (c) => c.claim_number,
  version: (c) => c.version,
  meta: (c) => CLAIM_STATUS_META[c.status],
  line: (c) => `${c.member_number} · ${c.service_name ?? "Service not recorded"} · ${money(c.billed_amount)}`,
});
const SOURCES: Record<ClaimDesk, DeskSource<StaffClaim, StaffClaimDetail>> = { provider: source("provider"), insurer: source("insurer") };

export interface ActionProps {
  claim: StaffClaimDetail;
  onChanged: (claim: StaffClaimDetail) => void;
}

function Detail({ desk, claim, updated, children }: { desk: ClaimDesk; claim: StaffClaimDetail; updated: boolean; children: ReactNode }) {
  return (
    <article className="card" aria-labelledby="desk-claim">
      <div className="card-head">
        <h2 id="desk-claim" className="mono">{claim.claim_number}</h2>
        <MetaBadge meta={CLAIM_STATUS_META[claim.status]} />
      </div>
      {updated && <p role="status" className="small">Saved. The member can see this status now.</p>}
      {claim.status_description && <p>{claim.status_description}</p>}
      <dl className="facts">
        <div><dt>Member</dt><dd className="mono">{claim.member_number}</dd></div>
        <div><dt>Service</dt><dd>{claim.service_name ?? "Not recorded"}</dd></div>
        <div><dt>Service date</dt><dd>{formatDate(claim.service_date)}</dd></div>
        <div><dt>Billed</dt><dd>{money(claim.billed_amount)}</dd></div>
        <div><dt>Prior authorization</dt><dd className="mono">{claim.prior_auth_number ?? "None given"}</dd></div>
        <div><dt>Provider</dt><dd>{claim.provider_name ?? "Not recorded"}</dd></div>
        {claim.filed_by === "MEMBER" && <div><dt>Sent by</dt><dd>The member, who paid this bill</dd></div>}
      </dl>
      <PaymentFacts amounts={claim.amounts} />
      <AttachedDocuments documents={claim.documents} />
      <RecordChecks checks={claim.checks} noun="claim" />
      {children}
      <section aria-labelledby="history-heading" className="claim-block">
        <h3 id="history-heading">History</h3>
        <ClaimTimeline events={claim.events} />
        <DeskClaimPdf desk={desk} number={claim.claim_number} />
      </section>
    </article>
  );
}

export function ClaimDeskPage({ desk, actions: Actions, opened, emptyHint }: {
  desk: ClaimDesk;
  actions: (props: ActionProps) => ReactNode;
  opened?: StaffClaimDetail | null;
  emptyHint: string;
}) {
  return (
    <DeskPage source={SOURCES[desk]} opened={opened} emptyHint={emptyHint}>
      {(claim, updated, onChanged) => (
        <Detail desk={desk} claim={claim} updated={updated}>
          <Actions key={`${claim.claim_number}-${claim.version}`} claim={claim} onChanged={onChanged} />
          {desk === "provider" && <ClaimAppeal key={claim.claim_number} claimNumber={claim.claim_number} status={claim.status} />}
        </Detail>
      )}
    </DeskPage>
  );
}
