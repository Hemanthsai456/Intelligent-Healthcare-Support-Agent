// What whoever submitted a claim can do until it is decided: answer the insurer, correct it, or cancel it.
import { useState, type FormEvent } from "react";

import { Button, ErrorState, LoadingState, TextField } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import type { ClaimCorrection, Eligibility, SubmitterAction } from "../../types/api";
import { DocumentPicker, type PickedDocument } from "./attachments";
import { ConfirmButton } from "./ConfirmButton";
import { OTHER, ServiceFields, today } from "./CoverageCheck";
import { ReplyForm } from "./ReplyForm";

export interface SubmittedClaim {
  version: number;
  service_date: string;
  service_name: string | null;
  /** Set only on a claim the member sent. */
  care_provider_name: string | null;
  billed_amount: string | null;
  prior_auth_number: string | null;
}

function CorrectionForm({ claim, options, onSend, onClose }: {
  claim: SubmittedClaim; options: Eligibility; onSend: (body: ClaimCorrection) => Promise<void>; onClose: () => void;
}) {
  const listed = options.services.some((s) => s.service_name === claim.service_name);
  const [date, setDate] = useState(claim.service_date);
  const [service, setService] = useState(listed ? claim.service_name! : OTHER);
  const [other, setOther] = useState(listed ? "" : claim.service_name ?? "");
  const [provider, setProvider] = useState(claim.care_provider_name ?? "");
  const [amount, setAmount] = useState(claim.billed_amount ?? "");
  const [authorization, setAuthorization] = useState(claim.prior_auth_number ?? "");
  const [reason, setReason] = useState("");
  const [documents, setDocuments] = useState<PickedDocument[]>([]);
  const { busy, error, run } = useSubmit();
  const own = claim.care_provider_name !== null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(() => onSend({
      version: claim.version, service_date: date, service_name: service === OTHER ? other.trim() : service,
      care_provider_name: own ? provider.trim() : null, billed_amount: amount,
      prior_auth_number: authorization.trim().toUpperCase() || null, reason: reason.trim(), document_ids: documents.map((d) => d.document_id),
    }));
  };
  return (
    <form className="claim-block" onSubmit={submit} aria-labelledby="correct-heading">
      <h3 id="correct-heading">Correct this claim</h3>
      <p className="small">Change what is wrong. The insurer sees the old and the new value.</p>
      <div className="claim-fields">
        <TextField label="Correct service date" type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} required />
        {own && <TextField label="Correct provider" value={provider} onChange={(e) => setProvider(e.target.value)} minLength={2} maxLength={150} required />}
        <ServiceFields eligibility={options} service={service} other={other} onService={setService} onOther={setOther} />
        <TextField label="Correct amount (USD)" type="number" min="0.01" step="0.01" max="99999999" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        <TextField label="Correct prior authorization number" value={authorization} onChange={(e) => setAuthorization(e.target.value)}
          pattern="[Ss][Yy][Nn]-[Aa][Uu][Tt][Hh]-[0-9]{4}-[0-9]{4,6}" title="Use the format SYN-AUTH-2027-100001" autoComplete="off" />
      </div>
      <TextField label="Why are you correcting it?" value={reason} onChange={(e) => setReason(e.target.value)} minLength={5} maxLength={500} required />
      <DocumentPicker picked={documents} onChange={setDocuments} purpose="SUPPORTING_DOCUMENT" hint="Add a file if it is missing." />
      <div className="button-row">
        <Button type="submit" busy={busy}>Send correction</Button>
        <Button variant="secondary" onClick={onClose}>Don't change it</Button>
      </div>
      {Boolean(error) && <ErrorState error={error} />}
    </form>
  );
}

export function SubmitterActions({ claim, actions, loadServices, onReply, onCorrect, onCancel }: {
  claim: SubmittedClaim;
  actions: readonly string[];
  loadServices: () => Promise<Eligibility>;
  onReply: (message: string, documentIds: string[]) => Promise<void>;
  onCorrect: (body: ClaimCorrection) => Promise<void>;
  onCancel: () => Promise<void>;
}) {
  const [options, setOptions] = useState<Eligibility | null>(null);
  const { busy, error, run } = useSubmit();
  const can = (action: SubmitterAction) => actions.includes(action);
  if (options) return <CorrectionForm claim={claim} options={options} onSend={onCorrect} onClose={() => setOptions(null)} />;
  return (
    <>
      {can("PROVIDE_INFORMATION") && <ReplyForm onSend={onReply} />}
      {can("CORRECT") && (
        <div className="claim-block claim-actions">
          <Button variant="secondary" disabled={busy} onClick={() => void run(async () => setOptions(await loadServices()))}>Correct this claim</Button>
        </div>
      )}
      {busy && <LoadingState label="Loading the services…" />}
      {Boolean(error) && <ErrorState error={error} />}
      {can("CANCEL") && (
        <ConfirmButton label="Cancel this claim" question="Cancel it? The insurer stops working on it. This can't be undone, but a new claim can be sent."
          yes="Yes, cancel the claim" onConfirm={onCancel} />
      )}
    </>
  );
}
