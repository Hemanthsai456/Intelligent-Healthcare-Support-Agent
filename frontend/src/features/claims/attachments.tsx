// Documents attached to a claim or a prior authorization request: choosing them, and opening them.
import { useEffect, useId, useState } from "react";

import { checkFile, typeNames } from "../../components/FileDropzone";
import { Button, ErrorState } from "../../components/ui";
import { DEFAULT_LIMITS, useUploadOptions } from "../../hooks/useUploadOptions";
import { useRequest } from "../../hooks/useRequest";
import { formatBytes } from "../../lib/format";
import { DownloadButton } from "../../pages/DocumentsPage";
import { documentsService } from "../../services";
import type { AttachedDocument, DeclaredPurpose } from "../../types/api";

export interface PickedDocument {
  document_id: string;
  original_filename: string;
}
const MAX_DOCUMENTS = 10;

/** Uploads files, or picks ones uploaded before. Nothing is shared until the form around it is sent. */
export function DocumentPicker({ picked, onChange, purpose, hint }: {
  picked: PickedDocument[];
  onChange: (picked: PickedDocument[]) => void;
  purpose: DeclaredPurpose;
  hint?: string;
}) {
  const id = useId();
  const limits = useUploadOptions() ?? DEFAULT_LIMITS;
  const mine = useRequest((signal) => documentsService.list(signal));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    void mine.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);

  const add = (document: PickedDocument) => {
    if (!picked.some((p) => p.document_id === document.document_id)) {
      onChange([...picked, { document_id: document.document_id, original_filename: document.original_filename }]);
    }
  };
  const upload = async (file: File) => {
    const check = checkFile(file, limits);
    setProblem(check.ok ? null : check.reason ?? "This file can't be used.");
    setError(null);
    if (!check.ok) return;
    setBusy(true);
    try {
      add(await documentsService.upload(file, purpose));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const earlier = (mine.state.status === "success" ? mine.state.data.items : [])
    .filter((d) => d.scan_status !== "QUARANTINED" && !picked.some((p) => p.document_id === d.document_id));
  const full = picked.length >= MAX_DOCUMENTS;

  return (
    <fieldset className="claim-attach">
      <legend>Documents</legend>
      <p id={`${id}-hint`} className="field-hint">
        {hint} {typeNames(limits)}, up to {formatBytes(limits.max_bytes)}. The insurer can open the files you attach.
      </p>
      {picked.length > 0 && (
        <ul className="claim-files">
          {picked.map((d) => (
            <li key={d.document_id}>
              <span>{d.original_filename}</span>
              <Button variant="secondary" aria-label={`Remove ${d.original_filename}`}
                onClick={() => onChange(picked.filter((p) => p.document_id !== d.document_id))}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      <div className="claim-fields">
        <div className="field">
          <label htmlFor={`${id}-file`}>Upload a file</label>
          <input id={`${id}-file`} type="file" aria-describedby={`${id}-hint`} disabled={busy || full}
            accept={limits.accepted_types.flatMap((t) => [...t.extensions, t.mime_type]).join(",")}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void upload(file);
            }} />
        </div>
        {earlier.length > 0 && (
          <div className="field">
            <label htmlFor={`${id}-earlier`}>Or use one you uploaded before</label>
            <select id={`${id}-earlier`} value="" disabled={full}
              onChange={(e) => {
                const found = earlier.find((d) => d.document_id === e.target.value);
                if (found) add(found);
              }}>
              <option value="">Choose a document</option>
              {earlier.map((d) => <option key={d.document_id} value={d.document_id}>{d.original_filename}</option>)}
            </select>
          </div>
        )}
      </div>
      <p role="status" className="small">{busy ? "Uploading and checking the file…" : ""}</p>
      {problem && <p role="alert" className="field-error">{problem}</p>}
      {Boolean(error) && <ErrorState error={error} />}
    </fieldset>
  );
}

export function AttachedDocuments({ documents, title = "Attached documents" }: { documents: AttachedDocument[]; title?: string }) {
  const headingId = useId();
  if (documents.length === 0) return null;
  return (
    <section className="claim-block" aria-labelledby={headingId}>
      <h3 id={headingId}>{title}</h3>
      <ul className="claim-files">
        {documents.map((d) => (
          <li key={d.document_id}>
            <span>{d.original_filename} <span className="muted small">{formatBytes(d.size_bytes)}</span></span>
            {d.available
              ? <DownloadButton documentId={d.document_id} name={d.original_filename} />
              : <span className="muted small">Removed after its storage period</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
