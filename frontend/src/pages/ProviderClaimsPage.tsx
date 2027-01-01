// Providers check coverage, submit claims for their own organization and answer the insurer's questions.
import { useState, type FormEvent } from "react";

import { Button, ErrorState, PageHeader, TextField } from "../components/ui";
import { BillImport, BillNotice, type ReadBill } from "../features/claims/BillImport";
import { DocumentPicker, type PickedDocument } from "../features/claims/attachments";
import { ClaimDeskPage, type ActionProps } from "../features/claims/ClaimDeskPage";
import { CoverageCheck, CoverageResult, OTHER, ServiceFields, today } from "../features/claims/CoverageCheck";
import { SubmitterActions } from "../features/claims/SubmitterActions";
import { useSubmit } from "../hooks/useSubmit";
import { claimOperationsService } from "../services/claim-operations";
import type { Eligibility, StaffClaimDetail } from "../types/api";

function ClinicActions({ claim, onChanged }: ActionProps) {
  const number = claim.claim_number;
  return (
    <SubmitterActions claim={{ ...claim, care_provider_name: null }} actions={claim.allowed_actions}
      loadServices={() => claimOperationsService.eligibility({ member_number: claim.member_number, service_date: claim.service_date })}
      onReply={async (message, document_ids) => onChanged(await claimOperationsService.provideInformation(number, { version: claim.version, message, document_ids }))}
      onCorrect={async (body) => onChanged(await claimOperationsService.correct(number, body))}
      onCancel={async () => onChanged(await claimOperationsService.cancel(number, claim.version))} />
  );
}

const approvalFor = (result: Eligibility, name: string) => result.authorizations.find((a) => a.service_name === name)?.auth_number ?? "";

/** `bill`: what an imported bill says. The fields start with it, and the person can change each one. */
function NewClaimForm({ bill, onSubmitted }: { bill: ReadBill | null; onSubmitted: (claim: StaffClaimDetail) => void }) {
  const facts = bill?.facts;
  const named = facts?.service_name ?? "";
  // The plan's service that the bill names, or OTHER with the bill's words (empty when the bill names none).
  const fromBill = (result: Eligibility) => (result.services.some((s) => s.service_name === named) ? named : OTHER);
  const [member, setMember] = useState(facts?.member_number ?? "");
  const [serviceDate, setServiceDate] = useState(facts?.service_date ?? "");
  const [eligibility, setEligibility] = useState<Eligibility | null>(bill?.eligibility ?? null);
  const [service, setService] = useState(bill?.eligibility ? fromBill(bill.eligibility) : "");
  const [otherService, setOtherService] = useState(named);
  const [amount, setAmount] = useState(facts?.billed_amount ?? "");
  const [authorization, setAuthorization] = useState(
    facts?.prior_auth_number ?? (bill?.eligibility ? approvalFor(bill.eligibility, named) : ""));
  const [documents, setDocuments] = useState<PickedDocument[]>(bill ? [bill.document] : []);
  const { busy, error, run } = useSubmit();

  const needsAuthorization = eligibility?.services.find((s) => s.service_name === service)?.prior_auth_required ?? false;
  const approved = eligibility ? approvalFor(eligibility, service) : "";
  const chooseService = (result: Eligibility, name: string) => {
    setService(name);
    setAuthorization(approvalFor(result, name)); // an approval already on file is filled in
  };
  const check = () =>
    void run(async () => {
      setEligibility(null);
      const result = await claimOperationsService.eligibility({ member_number: member.trim().toUpperCase(), service_date: serviceDate });
      setEligibility(result);
      chooseService(result, bill ? fromBill(result) : result.services[0]?.service_name ?? OTHER);
    });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!eligibility) return;
    void run(async () => {
      onSubmitted(await claimOperationsService.submit({
        member_number: eligibility.member_number,
        service_date: eligibility.service_date,
        service_name: service === OTHER ? otherService.trim() : service,
        billed_amount: amount,
        prior_auth_number: authorization.trim().toUpperCase() || null,
        document_ids: documents.map((d) => d.document_id),
      }));
    });
  };
  const authorizationHint = approved ? "Approved for this service and date."
    : needsAuthorization ? "This service needs one, and no approval is on file for this date." : "Only if there is one.";

  return (
    <section className="card section" aria-labelledby="new-claim">
      <h2 id="new-claim">Submit a claim</h2>
      {bill && <BillNotice bill={bill} />}
      <CoverageCheck member={member} date={serviceDate} dateLabel="Service date" max={today()} checked={eligibility !== null} busy={busy}
        onMember={(v) => { setMember(v); setEligibility(null); }} onDate={(v) => { setServiceDate(v); setEligibility(null); }} onCheck={check} />
      {eligibility && (
        <form className="claim-block" onSubmit={submit}>
          <CoverageResult eligibility={eligibility} />
          <div className="claim-fields">
            <ServiceFields eligibility={eligibility} service={service} other={otherService}
              onService={(name) => chooseService(eligibility, name)} onOther={setOtherService} />
            <TextField label="Billed amount (USD)" type="number" min="0.01" step="0.01" max="99999999" value={amount} onChange={(e) => setAmount(e.target.value)} required />
            <TextField label="Prior authorization number" hint={authorizationHint}
              value={authorization} onChange={(e) => setAuthorization(e.target.value)}
              pattern="[Ss][Yy][Nn]-[Aa][Uu][Tt][Hh]-[0-9]{4}-[0-9]{4,6}" title="Use the format SYN-AUTH-2027-100001" autoComplete="off" />
          </div>
          <DocumentPicker picked={documents} onChange={setDocuments} purpose="SUPPORTING_DOCUMENT" hint="Optional, such as an itemized bill." />
          <Button type="submit" busy={busy}>Submit claim</Button>
        </form>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

export function ProviderClaimsPage() {
  const [form, setForm] = useState<"new" | "import" | null>(null);
  const [bill, setBill] = useState<ReadBill | null>(null);
  const toggle = (which: "new" | "import") => { setForm((open) => (open === which ? null : which)); setBill(null); };
  const show = (claim: StaffClaimDetail) => { setOpened(claim); setForm(null); setBill(null); };
  const [opened, setOpened] = useState<StaffClaimDetail | null>(null);
  return (
    <>
      <PageHeader title="Claims" description="Submit claims to the simulated insurer and follow them to the decision."
        actions={
          <>
            <Button variant="secondary" onClick={() => toggle("import")}>{form === "import" ? "Close import" : "Import a bill (PDF)"}</Button>
            <Button variant={form === "new" ? "secondary" : "primary"} onClick={() => toggle("new")}>{form === "new" ? "Close form" : "New claim"}</Button>
          </>
        } />
      {form === "new" && <NewClaimForm bill={bill} onSubmitted={show} />}
      {form === "import" && <BillImport onRead={(read) => { setBill(read); setForm("new"); }} />}
      <ClaimDeskPage desk="provider" actions={ClinicActions} opened={opened} emptyHint="Use New claim to submit one, or import a bill." />
    </>
  );
}
