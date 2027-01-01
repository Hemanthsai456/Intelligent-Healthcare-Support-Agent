// The member's prior authorization requests: status, validity and what happened. It updates by itself.
import { useEffect, useState } from "react";

import { AUTHORIZATION_STATUS_META, MetaBadge } from "../components/status";
import { EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { AuthorizationTimeline, validity } from "../features/claims/parts";
import { AuthorizationPdf } from "../features/claims/RecordsPdf";
import { useOpenParam } from "../hooks/useOpenParam";
import { CLAIM_POLL_MS, usePolling } from "../hooks/usePolling";
import { useRequest } from "../hooks/useRequest";
import { formatDate } from "../lib/format";
import { authorizationsService } from "../services/authorizations";

export function MyAuthorizationsPage() {
  const list = useRequest((signal) => authorizationsService.mine(signal));
  useEffect(() => {
    void list.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);
  // A notification names one request: bring it into view once the list is there.
  const [wanted, setWanted] = useState<{ number: string } | null>(null);
  useOpenParam((number) => {
    setWanted({ number });
    if (list.state.status === "success") void list.refresh();
  });
  const loaded = list.state.status === "success";
  useEffect(() => {
    if (loaded && wanted) document.getElementById(wanted.number)?.scrollIntoView({ block: "start" });
  }, [loaded, wanted]);
  usePolling(() => {
    if (list.state.status === "success") void list.refresh();
  }, CLAIM_POLL_MS);

  return (
    <>
      <PageHeader title="Prior authorizations" description="Services your clinic asked the plan to approve before you have them." />
      {list.state.status === "loading" && <LoadingState label="Loading requests…" />}
      {list.state.status === "error" && <ErrorState error={list.state.error} onRetry={() => void list.run()} />}
      {list.state.status === "success" && list.state.data.items.length === 0 && (
        <EmptyState title="No requests yet">Your clinic sends the request. It appears here as soon as they do.</EmptyState>
      )}
      {list.state.status === "success" && list.state.data.items.map((a) => (
        <article key={a.auth_number} className="card section" aria-labelledby={a.auth_number}>
          <div className="card-head">
            <h2 id={a.auth_number}>{a.service_name}</h2>
            <MetaBadge meta={AUTHORIZATION_STATUS_META[a.status]} />
          </div>
          <p>{a.status_description}</p>
          <dl className="facts">
            <div><dt>Request number</dt><dd className="mono">{a.auth_number}</dd></div>
            <div><dt>Clinic</dt><dd>{a.provider_name}</dd></div>
            <div><dt>Planned date</dt><dd>{formatDate(a.service_date)}</dd></div>
            {a.valid_from && <div><dt>Valid</dt><dd>{validity(a)}</dd></div>}
          </dl>
          <AuthorizationTimeline events={a.events} />
          <AuthorizationPdf number={a.auth_number} />
        </article>
      ))}
    </>
  );
}
