// A clinic chooses a bill; what it says fills in the claim form. Nothing is sent here.
import { useId, useState, type ChangeEvent } from "react";

import { Alert, ErrorState } from "../../components/ui";
import { DEFAULT_LIMITS, useUploadOptions } from "../../hooks/useUploadOptions";
import { useSubmit } from "../../hooks/useSubmit";
import { checkFile, typeNames } from "../../components/FileDropzone";
import { formatBytes } from "../../lib/format";
import { documentsService } from "../../services";
import { claimOperationsService } from "../../services/claim-operations";
import type { BillReading, Eligibility } from "../../types/api";
import type { PickedDocument } from "./attachments";

export interface ReadBill {
  facts: BillReading;
  eligibility: Eligibility | null;
  document: PickedDocument;
}

export function BillImport({ onRead }: { onRead: (bill: ReadBill) => void }) {
  const id = useId();
  const limits = useUploadOptions() ?? DEFAULT_LIMITS;
  const { busy, error, run } = useSubmit();
  const [problem, setProblem] = useState<string | null>(null);

  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const check = checkFile(file, limits);
    setProblem(check.ok ? null : check.reason ?? "This file can't be used.");
    if (!check.ok) return;
    void run(async () => {
      const { document_id, original_filename } = await documentsService.upload(file, "SUPPORTING_DOCUMENT");
      const facts = await claimOperationsService.readBill(document_id);
      const { member_number, service_date } = facts;
      // A number or date the insurer doesn't know stays in the form, where "Check coverage" says what is wrong.
      const eligibility = member_number && service_date
        ? await claimOperationsService.eligibility({ member_number, service_date }).catch(() => null) : null;
      onRead({ facts, eligibility, document: { document_id, original_filename } });
    });
  };
  return (
    <section className="card section" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>Import a bill</h2>
      <p className="muted small">Choose the patient's bill. The claim form is filled in from it, and you check it before you send it.</p>
      <div className="field">
        <label htmlFor={`${id}-file`}>Bill</label>
        <input id={`${id}-file`} type="file" disabled={busy} aria-describedby={`${id}-hint`} onChange={choose}
          accept={limits.accepted_types.flatMap((t) => [...t.extensions, t.mime_type]).join(",")} />
        <p id={`${id}-hint`} className="field-hint">{typeNames(limits)}, up to {formatBytes(limits.max_bytes)}.</p>
      </div>
      <p role="status" className="small">{busy ? "Reading the bill…" : ""}</p>
      {problem && <Alert tone="danger" title="This file can't be used">{problem}</Alert>}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}

/** Says what was read and what is still missing. */
export function BillNotice({ bill }: { bill: ReadBill }) {
  const { facts } = bill;
  if (!facts.readable) return <Alert tone="warning" title="No text could be read from this bill">Fill in the form yourself. The bill is attached.</Alert>;
  const missing = [
    !facts.member_number && "member number", !facts.service_date && "service date",
    !facts.service_name && "service", !facts.billed_amount && "amount",
  ].filter(Boolean).join(", ");
  return (
    <Alert tone={missing ? "warning" : "success"} title={`Filled in from ${bill.document.original_filename}`}>
      {missing && `Not found in the bill: ${missing}. `}Compare each field with the bill before you submit.
    </Alert>
  );
}
