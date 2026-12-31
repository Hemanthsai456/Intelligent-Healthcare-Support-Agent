// The appeal on one denied claim, for the member and for the clinic: file it, answer questions, follow it.
import { useEffect, useState, type FormEvent } from "react";

import { APPEAL_STATUS_META, MetaBadge } from "../../components/status";
import { Button, ErrorState } from "../../components/ui";
import { CLAIM_POLL_MS, usePolling } from "../../hooks/usePolling";
import { useRequest } from "../../hooks/useRequest";
import { useSubmit } from "../../hooks/useSubmit";
import { appealsService } from "../../services/appeals";
import type { AppealDetail, ClaimStatus } from "../../types/api";
import { AttachedDocuments, DocumentPicker, type PickedDocument } from "./attachments";
import { ConfirmButton } from "./ConfirmButton";
import { AppealTimeline } from "./parts";
import { ReplyForm } from "./ReplyForm";

function FileForm({ claimNumber, onFiled }: { claimNumber: string; onFiled: () => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [documents, setDocuments] = useState<PickedDocument[]>([]);
  const { busy, error, run } = useSubmit();
  if (!open) return <Button onClick={() => setOpen(true)}>Appeal this denial</Button>;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await appealsService.file({ claim_number: claimNumber, reason: reason.trim(), document_ids: documents.map((d) => d.document_id) });
      onFiled();
    });
  };
  return (
    <form onSubmit={submit}>
      <div className="field">
        <label htmlFor="appeal-reason">Why should the insurer change its decision?</label>
        <textarea id="appeal-reason" rows={4} value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} maxLength={1000} required />
      </div>
      <DocumentPicker picked={documents} onChange={setDocuments} purpose="SUPPORTING_DOCUMENT" hint="Optional, such as a letter, a bill or clinical notes." />
      <div className="claim-actions">
        <Button type="submit" busy={busy}>Send appeal</Button>
        <Button variant="secondary" onClick={() => setOpen(false)}>Not now</Button>
      </div>
      {Boolean(error) && <ErrorState error={error} />}
    </form>
  );
}

function AppealCard({ appeal, onChanged }: { appeal: AppealDetail; onChanged: () => void }) {
  return (
    <>
      <p>
        <MetaBadge meta={APPEAL_STATUS_META[appeal.status]} /> <span className="mono small">{appeal.appeal_number}</span>
      </p>
      <p>{appeal.status_description}</p>
      {appeal.reason
        ? <p className="claim-note"><strong>Reason given:</strong> {appeal.reason}</p>
        : <p className="muted small">Filed by the {appeal.filed_by === "MEMBER" ? "member" : "clinic"}. Their reason and files aren't shown here.</p>}
      <AttachedDocuments documents={appeal.documents} title="Files sent with the appeal" />
      <AppealTimeline events={appeal.events} />
      {appeal.allowed_actions.includes("PROVIDE_INFORMATION") && (
        <ReplyForm key={appeal.version} onSend={async (message, document_ids) => {
          await appealsService.provideInformation(appeal.appeal_number, { version: appeal.version, message, document_ids });
          onChanged();
        }} />
      )}
      {appeal.allowed_actions.includes("WITHDRAW") && (
        <ConfirmButton label="Withdraw the appeal" question="Withdraw it? The claim stays denied." yes="Yes, withdraw it"
          onConfirm={async () => {
            await appealsService.withdraw(appeal.appeal_number, appeal.version);
            onChanged();
          }} />
      )}
    </>
  );
}

export function ClaimAppeal({ claimNumber, status }: { claimNumber: string; status: ClaimStatus }) {
  const decided = status === "PROCESSED_DENIED" || status === "PROCESSED_PAID";
  const list = useRequest((signal, number: string) => appealsService.forClaim(number, signal));
  const reload = () => void list.refresh(claimNumber);
  useEffect(() => {
    if (decided) void list.run(claimNumber);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run is stable
  }, [claimNumber, decided]);
  usePolling(() => {
    if (list.state.status === "success") reload();
  }, CLAIM_POLL_MS, decided);

  if (!decided) return null;
  if (list.state.status === "error") return <ErrorState error={list.state.error} onRetry={reload} />;
  if (list.state.status !== "success") return null;
  const [latest] = list.state.data.items;
  const canFile = status === "PROCESSED_DENIED" && (!latest || latest.status === "WITHDRAWN");
  if (!latest && !canFile) return null;
  return (
    <section className="claim-block" aria-labelledby="appeal-heading">
      <h3 id="appeal-heading">Appeal</h3>
      {latest && <AppealCard appeal={latest} onChanged={reload} />}
      {canFile && (
        <>
          <p className="small">Someone who didn't deny the claim reviews it again. The last day to appeal is in the denial letter; it isn't in this record.</p>
          <FileForm claimNumber={claimNumber} onFiled={reload} />
        </>
      )}
    </section>
  );
}
