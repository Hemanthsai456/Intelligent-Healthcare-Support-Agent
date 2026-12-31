// A member sends the insurer a bill they paid themselves.
import { useEffect, useState, type FormEvent } from "react";

import { Button, ErrorState, LoadingState, TextField } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { useSubmit } from "../../hooks/useSubmit";
import { memberClaimsService } from "../../services/claim-operations";
import { DocumentPicker, type PickedDocument } from "./attachments";
import { CoverageResult, OTHER, ServiceFields, today } from "./CoverageCheck";

export function MemberClaimForm({ onSubmitted }: { onSubmitted: (claimNumber: string) => void }) {
  const [date, setDate] = useState("");
  const [service, setService] = useState("");
  const [other, setOther] = useState("");
  const [provider, setProvider] = useState("");
  const [amount, setAmount] = useState("");
  const [documents, setDocuments] = useState<PickedDocument[]>([]);
  const options = useRequest((signal, day: string) => memberClaimsService.eligibility(day, signal));
  const { busy, error, run } = useSubmit();
  const day = date >= "2000-01-01" ? date : today(); // while a year is being typed, or before a date is chosen

  useEffect(() => {
    void options.refresh(day);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refresh is stable
  }, [day]);

  if (options.state.status === "error") return <ErrorState error={options.state.error} onRetry={() => void options.run(day)} />;
  if (options.state.status !== "success") return <LoadingState label="Loading your plan's services…" />;
  const plan = options.state.data;
  const chosen = service || (plan.services[0]?.service_name ?? OTHER);
  const approval = date && plan.service_date === date ? plan.authorizations.find((a) => a.service_name === chosen)?.auth_number : undefined;
  const needed = plan.services.find((s) => s.service_name === chosen)?.prior_auth_required ?? false;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const claim = await memberClaimsService.submit({
        service_date: date, service_name: chosen === OTHER ? other.trim() : chosen, care_provider_name: provider.trim(),
        billed_amount: amount, prior_auth_number: approval ?? null, document_ids: documents.map((d) => d.document_id),
      });
      onSubmitted(claim.claim_number);
    });
  };
  return (
    <section className="card section" aria-labelledby="own-claim">
      <h2 id="own-claim">Submit a claim</h2>
      <p>Use this when you paid the bill yourself. If your clinic bills the insurer, it sends the claim for you.</p>
      <form onSubmit={submit}>
        <div className="claim-fields">
          <TextField label="Date of the visit" type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} required />
          <TextField label="Doctor or clinic" value={provider} onChange={(e) => setProvider(e.target.value)} minLength={2} maxLength={150} autoComplete="off" required />
          <ServiceFields eligibility={plan} service={chosen} other={other} onService={setService} onOther={setOther} />
          <TextField label="Amount on the bill (USD)" type="number" min="0.01" step="0.01" max="99999999" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        </div>
        {date && plan.service_date === date && <CoverageResult eligibility={plan} />}
        {approval && <p className="small">Your prior authorization <span className="mono">{approval}</span> is added to the claim.</p>}
        {date && needed && !approval && <p className="small">This service needs a prior authorization, and none is on file for this date. The insurer may deny the claim.</p>}
        <DocumentPicker picked={documents} onChange={setDocuments} purpose="SUPPORTING_DOCUMENT" hint="Add the itemized bill or receipt. Without it the insurer may ask for it." />
        <Button type="submit" busy={busy}>Submit claim</Button>
        {Boolean(error) && <ErrorState error={error} />}
      </form>
    </section>
  );
}
