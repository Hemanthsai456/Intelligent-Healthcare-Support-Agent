// Providers ask the insurer to approve a service before it happens, with documents that support it.
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Button, ErrorState, PageHeader } from "../components/ui";
import { DocumentPicker, type PickedDocument } from "../features/claims/attachments";
import { AuthorizationDeskPage, type AuthorizationActionProps } from "../features/claims/AuthorizationDeskPage";
import { ConfirmButton } from "../features/claims/ConfirmButton";
import { CoverageCheck, CoverageResult, OTHER, ServiceFields, today } from "../features/claims/CoverageCheck";
import { ReplyForm } from "../features/claims/ReplyForm";
import { useSubmit } from "../hooks/useSubmit";
import { authorizationsService } from "../services/authorizations";
import { claimOperationsService } from "../services/claim-operations";
import type { AuthorizationDetail, Eligibility } from "../types/api";

function ProviderActions({ request, onChanged }: AuthorizationActionProps) {
  return (
    <>
      {request.allowed_actions.includes("PROVIDE_INFORMATION") && (
        <ReplyForm onSend={async (message, document_ids) =>
          onChanged(await authorizationsService.provideInformation(request.auth_number, { version: request.version, message, document_ids }))} />
      )}
      {request.allowed_actions.includes("CANCEL") && (
        <ConfirmButton label="Cancel this request" question="Cancel this request? It can't be reopened." yes="Yes, cancel it"
          onConfirm={async () => onChanged(await authorizationsService.cancel(request.auth_number, request.version))} />
      )}
    </>
  );
}

function NewRequestForm({ onSubmitted }: { onSubmitted: (request: AuthorizationDetail) => void }) {
  const [member, setMember] = useState("");
  const [serviceDate, setServiceDate] = useState("");
  const [eligibility, setEligibility] = useState<Eligibility | null>(null);
  const [service, setService] = useState("");
  const [otherService, setOtherService] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [justification, setJustification] = useState("");
  const [documents, setDocuments] = useState<PickedDocument[]>([]);
  const { busy, error, run } = useSubmit();

  const chosen = eligibility?.services.find((s) => s.service_name === service);
  const check = () =>
    void run(async () => {
      setEligibility(null);
      const result = await claimOperationsService.eligibility({ member_number: member.trim().toUpperCase(), service_date: serviceDate });
      setEligibility(result);
      setService((result.services.find((s) => s.prior_auth_required) ?? result.services[0])?.service_name ?? OTHER);
    });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!eligibility) return;
    void run(async () => {
      onSubmitted(await authorizationsService.submit({
        member_number: eligibility.member_number,
        service_date: eligibility.service_date,
        service_name: service === OTHER ? otherService.trim() : service,
        urgency: urgent ? "URGENT" : "STANDARD",
        justification: justification.trim(),
        document_ids: documents.map((d) => d.document_id),
      }));
    });
  };

  return (
    <section className="card section" aria-labelledby="new-request">
      <h2 id="new-request">Request prior authorization</h2>
      <CoverageCheck member={member} date={serviceDate} dateLabel="Planned date" min={today()} checked={eligibility !== null} busy={busy}
        onMember={(v) => { setMember(v); setEligibility(null); }} onDate={(v) => { setServiceDate(v); setEligibility(null); }} onCheck={check} />
      {eligibility && (
        <form className="claim-block" onSubmit={submit}>
          <CoverageResult eligibility={eligibility} />
          <div className="claim-fields">
            <ServiceFields eligibility={eligibility} service={service} other={otherService} onService={setService} onOther={setOtherService} />
          </div>
          {chosen && !chosen.prior_auth_required && (
            <p className="muted small">This plan doesn't require prior authorization for this service. You can still ask.</p>
          )}
          <div className="field">
            <label htmlFor="justification">Why the service is needed</label>
            <textarea id="justification" rows={3} value={justification} onChange={(e) => setJustification(e.target.value)} minLength={10} maxLength={1000} required />
          </div>
          <label className="check-row">
            <input type="checkbox" checked={urgent} onChange={(e) => setUrgent(e.target.checked)} /> Urgent: put it first in the insurer's queue
          </label>
          <DocumentPicker picked={documents} onChange={setDocuments} purpose="PA_REQUEST" hint="At least one, such as the referral or clinical notes." />
          <p className="small">Not sure they are complete? <Link to="/readiness">Check them in PA readiness</Link> first.</p>
          <Button type="submit" busy={busy} disabled={documents.length === 0}>Send request</Button>
        </form>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

export function ProviderAuthorizationsPage() {
  const [showForm, setShowForm] = useState(false);
  const [opened, setOpened] = useState<AuthorizationDetail | null>(null);
  return (
    <>
      <PageHeader title="Prior authorizations" description="Ask the simulated insurer to approve a service before it happens."
        actions={<Button variant={showForm ? "secondary" : "primary"} onClick={() => setShowForm((v) => !v)}>{showForm ? "Close form" : "New request"}</Button>} />
      {showForm && <NewRequestForm onSubmitted={(request) => { setOpened(request); setShowForm(false); }} />}
      <AuthorizationDeskPage desk="provider" actions={ProviderActions} opened={opened} emptyHint="Use New request to send one." />
    </>
  );
}
