// The provider's answer to a question from the insurer, on a claim or an authorization request.
import { useState, type FormEvent } from "react";

import { Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { DocumentPicker, type PickedDocument } from "./attachments";

export function ReplyForm({ onSend }: { onSend: (message: string, documentIds: string[]) => Promise<void> }) {
  const [message, setMessage] = useState("");
  const [documents, setDocuments] = useState<PickedDocument[]>([]);
  const { busy, error, run } = useSubmit();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(() => onSend(message.trim(), documents.map((d) => d.document_id)));
  };
  return (
    <form className="claim-block" onSubmit={submit}>
      <h3>Send the requested information</h3>
      <div className="field">
        <label htmlFor="info-message">Your reply to the insurer</label>
        <textarea id="info-message" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} minLength={5} maxLength={500} required />
      </div>
      <DocumentPicker picked={documents} onChange={setDocuments} purpose="SUPPORTING_DOCUMENT" hint="Add files if the insurer asked for them." />
      <Button type="submit" busy={busy}>Send to insurer</Button>
      {Boolean(error) && <ErrorState error={error} />}
    </form>
  );
}
