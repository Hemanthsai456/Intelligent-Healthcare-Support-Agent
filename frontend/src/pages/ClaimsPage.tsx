import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { CLAIM_STATUS_META, MetaBadge } from "../components/status";
import { Alert, Button, EmptyState, ErrorState, LoadingState, PageHeader, TextField } from "../components/ui";
import { useSession } from "../features/auth/session";
import { ClaimAppeal } from "../features/claims/ClaimAppeal";
import { AttachedDocuments } from "../features/claims/attachments";
import { FhirDownload, RecordDownload } from "../features/claims/Fhir";
import { MemberClaimForm } from "../features/claims/MemberClaimForm";
import { ClaimTimeline, PaymentFacts } from "../features/claims/parts";
import { SubmitterActions } from "../features/claims/SubmitterActions";
import { useOpenParam } from "../hooks/useOpenParam";
import { CLAIM_POLL_MS, usePolling } from "../hooks/usePolling";
import { useRequest } from "../hooks/useRequest";
import { isApiError } from "../lib/errors";
import { formatDate, formatDateTime } from "../lib/format";
import { claimsService } from "../services";
import { fhirService } from "../services/fhir";
import { claimOperationsService, memberClaimsService } from "../services/claim-operations";
import { CLAIM_STATUSES, type ClaimDetail, type ClaimStatus, type ClaimSummary } from "../types/api";

export const CLAIM_NUMBER_PATTERN = /^SYN-CLM-\d{4}-\d{6}$/;

/** The steps, the payment and what the member can do with their own claim, loaded again whenever the claim's status changes. */
function ClaimProgress({ claim, onChanged }: { claim: ClaimDetail; onChanged: () => void }) {
  const history = useRequest((signal, number: string) => claimOperationsService.history(number, signal));
  useEffect(() => {
    void history.refresh(claim.claim_number);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refresh is stable
  }, [claim.claim_number, claim.last_status_change_at]);
  if (history.state.status === "error") return <p className="muted small">The history couldn't be loaded.</p>;
  if (history.state.status !== "success") return null;
  const steps = history.state.data;
  const number = claim.claim_number;
  const after = (change: Promise<unknown>) => change.then(() => {
    onChanged();
    void history.refresh(number);
  });
  return (
    <>
      <AttachedDocuments documents={steps.documents} />
      <SubmitterActions key={`${number}-${steps.version}`} actions={steps.allowed_actions}
        claim={{ ...claim, version: steps.version, service_name: steps.service_name, care_provider_name: claim.provider_name,
          billed_amount: steps.amounts.billed, prior_auth_number: steps.prior_auth_number }}
        loadServices={() => memberClaimsService.eligibility(claim.service_date)}
        onReply={(message, document_ids) => after(memberClaimsService.provideInformation(number, { version: steps.version, message, document_ids }))}
        onCorrect={(body) => after(memberClaimsService.correct(number, body))}
        onCancel={() => after(memberClaimsService.cancel(number, steps.version))} />
      <section className="claim-block" aria-labelledby="progress-heading">
        <PaymentFacts amounts={steps.amounts} />
        <h3 id="progress-heading">What happened</h3>
        <ClaimTimeline events={steps.events} reader="MEMBER" />
        <RecordDownload number={number} />
      </section>
    </>
  );
}

function ClaimCard({ claim, onChanged }: { claim: ClaimDetail; onChanged: () => void }) {
  const meta = CLAIM_STATUS_META[claim.status];
  return (
    <article className="card" aria-labelledby="claim-title">
      <div className="card-head">
        <h2 id="claim-title" className="mono">
          {claim.claim_number}
        </h2>
        <MetaBadge meta={meta} />
      </div>
      <p className="muted small">From your claim record</p>
      <dl className="facts">
        <div>
          <dt>Status meaning</dt>
          <dd>{meta.help}</dd>
        </div>
        {claim.status_description && (
          <div>
            <dt>Details</dt>
            <dd>{claim.status_description}</dd>
          </div>
        )}
        <div>
          <dt>Provider</dt>
          <dd>{claim.provider_name ?? "Not recorded"}</dd>
        </div>
        <div>
          <dt>Sent by</dt>
          <dd>{claim.filed_by === "MEMBER" ? "You" : "Your provider"}</dd>
        </div>
        <div>
          <dt>Service date</dt>
          <dd>{formatDate(claim.service_date)}</dd>
        </div>
        <div>
          <dt>Submitted</dt>
          <dd>{formatDate(claim.submission_date)}</dd>
        </div>
        <div>
          <dt>Last updated</dt>
          <dd>{formatDateTime(claim.last_status_change_at)}</dd>
        </div>
        <div>
          <dt>Plan</dt>
          <dd className="mono">{claim.plan_code}</dd>
        </div>
      </dl>
      <ClaimProgress claim={claim} onChanged={onChanged} />
      {claim.status === "PROCESSED_DENIED" && (
        <p>
          <Link to="/denials">Get help with this denial</Link>
        </p>
      )}
      <ClaimAppeal key={claim.claim_number} claimNumber={claim.claim_number} status={claim.status} />
    </article>
  );
}

function ClaimLookup({ initial, onChanged }: { initial: { number: string } | null; onChanged: () => void }) {
  const [value, setValue] = useState("");
  const [inputError, setInputError] = useState<string | null>(null);
  const lookup = useRequest((signal, number: string) => claimsService.get(number, signal));

  useEffect(() => {
    if (initial) {
      setValue(initial.number);
      setInputError(null);
      void lookup.run(initial.number);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run is stable
  }, [initial]);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const number = value.trim().toUpperCase();
    if (!CLAIM_NUMBER_PATTERN.test(number)) {
      setInputError("Use the format SYN-CLM-2026-000101.");
      lookup.reset(); // don't leave an earlier result next to the new, invalid input
      return;
    }
    setInputError(null);
    void lookup.run(number);
  };

  const { state } = lookup;
  const shown = state.status === "success" ? state.data.claim_number : null;
  usePolling(() => shown && void lookup.refresh(shown), CLAIM_POLL_MS, shown !== null);
  return (
    <section aria-labelledby="lookup-heading" className="section">
      <h2 id="lookup-heading">Look up a claim</h2>
      <form className="inline-form" onSubmit={onSubmit} noValidate>
        <TextField
          label="Claim number"
          hint="Shown on your claim documents, e.g. SYN-CLM-2026-000101"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          error={inputError}
          autoComplete="off"
          spellCheck={false}
        />
        <Button type="submit" busy={state.status === "loading"}>
          Look up
        </Button>
      </form>
      <div aria-live="polite">
        {state.status === "loading" && <LoadingState label="Looking up claim…" />}
        {state.status === "error" &&
          (isApiError(state.error) && state.error.isNotFound ? (
            <Alert tone="warning" title="No claim found">
              We couldn't find a claim with that number on your account. Check the number and try again.
            </Alert>
          ) : (
            <ErrorState error={state.error} onRetry={() => void lookup.run(value.trim().toUpperCase())} />
          ))}
        {state.status === "success" && <ClaimCard claim={state.data} onChanged={() => {
          void lookup.refresh(state.data.claim_number);
          onChanged();
        }} />}
      </div>
    </section>
  );
}

function ClaimList({ onSelect, changes }: { onSelect: (claimNumber: string) => void; changes: number }) {
  const [statusFilter, setStatusFilter] = useState<ClaimStatus | "">("");
  const [items, setItems] = useState<ClaimSummary[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const page = useRequest((signal, filter: ClaimStatus | "", after: string | null) =>
    claimsService.list({ status: filter ? [filter] : undefined, limit: 10, cursor: after }, signal),
  );

  const load = async (filter: ClaimStatus | "", after: string | null) => {
    const result = await page.run(filter, after);
    if (result) {
      setItems((prev) => (after ? [...prev, ...result.items] : result.items));
      setCursor(result.next_cursor);
    }
  };

  useEffect(() => {
    void load(statusFilter, null);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload only when the filter or a claim changes
  }, [statusFilter, changes]);

  // Keeps the first page live. After "Load more" the list stays as it is, so rows don't jump while reading.
  usePolling(() => {
    void page.refresh(statusFilter, null).then((result) => {
      if (!result) return;
      setItems(result.items);
      setCursor(result.next_cursor);
    });
  }, CLAIM_POLL_MS, page.state.status === "success" && items.length <= 10);

  const loading = page.state.status === "loading";
  return (
    <section aria-labelledby="list-heading" className="section">
      <div className="section-head">
        <h2 id="list-heading">Your claims</h2>
        <div className="field field-inline">
          <label htmlFor="status-filter">Status</label>
          <select id="status-filter" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as ClaimStatus | "")}>
            <option value="">All statuses</option>
            {CLAIM_STATUSES.map((s) => (
              <option key={s} value={s}>
                {CLAIM_STATUS_META[s].label}
              </option>
            ))}
          </select>
        </div>
      </div>
      {page.state.status === "error" && <ErrorState error={page.state.error} onRetry={() => void load(statusFilter, null)} />}
      {loading && items.length === 0 && <LoadingState label="Loading claims…" />}
      {page.state.status === "success" && items.length === 0 && (
        <EmptyState title="No claims to show">{statusFilter ? "No claims have this status." : "You have no claims on record."}</EmptyState>
      )}
      {items.length > 0 && (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Your claims, newest first</caption>
            <thead>
              <tr>
                <th scope="col">Claim number</th>
                <th scope="col">Status</th>
                <th scope="col">Submitted</th>
                <th scope="col">Last updated</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.claim_number}>
                  <td className="mono" data-label="Claim">{c.claim_number}</td>
                  <td data-label="Status">
                    <MetaBadge meta={CLAIM_STATUS_META[c.status]} />
                  </td>
                  <td data-label="Submitted">{formatDate(c.submission_date)}</td>
                  <td data-label="Updated">{formatDateTime(c.last_status_change_at)}</td>
                  <td>
                    <Button variant="ghost" className="btn-sm" onClick={() => onSelect(c.claim_number)}>
                      View<span className="sr-only"> claim {c.claim_number}</span>
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cursor && (
        <Button variant="secondary" busy={loading} onClick={() => void load(statusFilter, cursor)}>
          Load more
        </Button>
      )}
    </section>
  );
}

export function ClaimsPage() {
  const member = useSession().user?.member?.member_number;
  // An object, so that choosing the same claim again opens it again.
  const [selected, setSelected] = useState<{ number: string } | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [changes, setChanges] = useState(0);
  const changed = () => setChanges((n) => n + 1);
  useOpenParam((number) => setSelected({ number }));
  return (
    <>
      <PageHeader
        title="My claims"
        description="Your clinic usually sends claims. Paid a bill yourself? Submit it here. The insurer's staff decide, and this page updates by itself."
        actions={
          <>
            {member && <FhirDownload name={`my-records-${member}`} load={() => fhirService.everything(member)}>Download my records</FhirDownload>}
            <Button variant={showForm ? "secondary" : "primary"} onClick={() => setShowForm((v) => !v)}>{showForm ? "Close form" : "Submit a claim"}</Button>
          </>
        }
      />
      {showForm && (
        <MemberClaimForm onSubmitted={(number) => {
          setShowForm(false);
          setSelected({ number });
          changed();
        }} />
      )}
      <div className="two-col">
        <ClaimLookup initial={selected} onChanged={changed} />
        <ClaimList changes={changes} onSelect={(number) => setSelected({ number })} />
      </div>
    </>
  );
}
