// Prior authorization requests on the shared desk screen, for the provider and for the insurer.
import type { ReactNode } from "react";

import { AUTHORIZATION_STATUS_META, MetaBadge } from "../../components/status";
import { formatDate } from "../../lib/format";
import { authorizationsService } from "../../services/authorizations";
import type { ClaimDesk } from "../../services/claim-operations";
import type { Authorization, AuthorizationDetail, AuthorizationStatus } from "../../types/api";
import { AttachedDocuments } from "./attachments";
import { DeskPage, type DeskSource } from "./DeskPage";
import { AuthorizationTimeline, RecordChecks, validity } from "./parts";
import { DeskAuthorizationPdf } from "./RecordsPdf";

const source = (desk: ClaimDesk): DeskSource<Authorization, AuthorizationDetail> => ({
  title: "Requests",
  noun: "request",
  filters: [
    { value: "open", label: "Open requests", statuses: ["SUBMITTED", "IN_REVIEW", "PENDING_INFORMATION"] },
    { value: "PENDING_INFORMATION", label: "Pending information", statuses: ["PENDING_INFORMATION"] },
    { value: "done", label: "Approved and denied", statuses: ["APPROVED", "DENIED"] },
    { value: "all", label: "All requests", statuses: [] },
  ],
  list: (statuses, signal) => authorizationsService.list(desk, statuses as AuthorizationStatus[], signal),
  get: (number, signal) => authorizationsService.get(desk, number, signal),
  number: (a) => a.auth_number,
  version: (a) => a.version,
  meta: (a) => AUTHORIZATION_STATUS_META[a.status],
  line: (a) => `${a.urgency === "URGENT" ? "Urgent · " : ""}${a.member_number} · ${a.service_name} · ${formatDate(a.service_date)}`,
});
const SOURCES: Record<ClaimDesk, DeskSource<Authorization, AuthorizationDetail>> = { provider: source("provider"), insurer: source("insurer") };

export interface AuthorizationActionProps {
  request: AuthorizationDetail;
  onChanged: (request: AuthorizationDetail) => void;
}

export function AuthorizationDeskPage({ desk, actions: Actions, opened, emptyHint }: {
  desk: ClaimDesk;
  actions: (props: AuthorizationActionProps) => ReactNode;
  opened?: AuthorizationDetail | null;
  emptyHint: string;
}) {
  return (
    <DeskPage source={SOURCES[desk]} opened={opened} emptyHint={emptyHint}>
      {(a, updated, onChanged) => (
        <article className="card" aria-labelledby="desk-request">
          <div className="card-head">
            <h2 id="desk-request" className="mono">{a.auth_number}</h2>
            <MetaBadge meta={AUTHORIZATION_STATUS_META[a.status]} />
          </div>
          {updated && <p role="status" className="small">Saved. The member can see this status now.</p>}
          <p>{a.status_description}</p>
          <dl className="facts">
            <div><dt>Member</dt><dd className="mono">{a.member_number}</dd></div>
            <div><dt>Service</dt><dd>{a.service_name}</dd></div>
            <div><dt>Planned date</dt><dd>{formatDate(a.service_date)}</dd></div>
            <div><dt>Urgency</dt><dd>{a.urgency === "URGENT" ? "Urgent" : "Standard"}</dd></div>
            <div><dt>Provider</dt><dd>{a.provider_name}</dd></div>
            {a.valid_from && <div><dt>Valid</dt><dd>{validity(a)}</dd></div>}
          </dl>
          <section className="claim-block" aria-labelledby="why-heading">
            <h3 id="why-heading">Why the service is needed</h3>
            <p className="claim-note">{a.justification}</p>
          </section>
          <AttachedDocuments documents={a.documents} />
          <RecordChecks checks={a.checks} noun="request" />
          <Actions key={`${a.auth_number}-${a.version}`} request={a} onChanged={onChanged} />
          <section aria-labelledby="history-heading" className="claim-block">
            <h3 id="history-heading">History</h3>
            <AuthorizationTimeline events={a.events} />
            <DeskAuthorizationPdf desk={desk} number={a.auth_number} />
          </section>
        </article>
      )}
    </DeskPage>
  );
}
