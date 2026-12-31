// The first step: what was denied, what to upload, and the upload itself. Limits come from the server.
import { useEffect, useRef, useState } from "react";

import { FileDropzone, typeNames, type FileCheck } from "../../components/FileDropzone";
import { Alert, Button } from "../../components/ui";
import { useRequest } from "../../hooks/useRequest";
import { DEFAULT_LIMITS, useUploadOptions } from "../../hooks/useUploadOptions";
import { isApiError } from "../../lib/errors";
import { formatBytes, formatDateTime } from "../../lib/format";
import { denialsService, documentsService } from "../../services";
import type { DenialChosenType } from "../../types/api";
import { DENIAL_TEXT } from "./denial-i18n";
import { useDenialLanguage } from "./denial-language";
import { CHOSEN_TYPES } from "./denial-text";
import { DenialError } from "./parts";
import { Stages } from "./Stages";

/** A picture of a chosen image, made in the browser. A data: URL, because the page's security policy allows no blob:. */
function Preview({ file, alt, none }: { file: File; alt: string; none: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const isImage = file.type.startsWith("image/");
  useEffect(() => {
    setUrl(null);
    if (!isImage) return;
    const reader = new FileReader();
    reader.onload = () => setUrl(reader.result as string);
    reader.readAsDataURL(file);
    return () => {
      reader.onload = null;
    };
  }, [file, isImage]);
  if (!isImage) return <p className="muted small">{none}</p>;
  return url && <img className="upload-preview" src={url} alt={alt} />;
}

export function StartPanel({ onStarted }: { onStarted: (id: string) => void }) {
  const lang = useDenialLanguage();
  const t = DENIAL_TEXT[lang];
  const [kind, setKind] = useState<DenialChosenType>("NOT_SURE");
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<FileCheck | null>(null);
  const [existing, setExisting] = useState("");
  const [sent, setSent] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const [error, setError] = useState<{ cause: unknown; again: () => void } | null>(null);
  const stop = useRef<AbortController | null>(null);
  const uploaded = useRef<string | null>(null); // set once this file is stored, so a retry doesn't store it twice
  const options = useUploadOptions();
  const limits = options ?? DEFAULT_LIMITS;
  const types = typeNames(limits, t.or);
  const size = formatBytes(limits.max_bytes);
  const docs = useRequest((signal) => documentsService.list(signal));
  useEffect(() => {
    void docs.run();
    return () => stop.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial load
  }, []);
  const usable = docs.state.status === "success" ? docs.state.data.items.filter((d) => d.scan_status !== "QUARANTINED") : [];
  const problem = { type: t.badType(types), mismatch: t.badMatch, empty: t.badEmpty, size: t.badSize(size) };

  const start = async (documentId?: string) => {
    if (busy || (!documentId && (!file || !check?.ok))) return;
    setBusy(true);
    setError(null);
    setCancelled(false);
    try {
      let id = documentId ?? uploaded.current;
      if (!id) {
        stop.current = new AbortController();
        setSent(0);
        id = (await documentsService.uploadWithProgress(file!, "DENIAL_NOTICE", setSent, stop.current.signal)).document_id;
        uploaded.current = id;
        stop.current = null; // stored: there is nothing left to cancel
      }
      onStarted((await denialsService.create(id, kind)).denial_id);
    } catch (e) {
      if (isApiError(e) && e.kind === "aborted") setCancelled(true);
      else setError({ cause: e, again: () => void start(documentId) });
    } finally {
      stop.current = null;
      setBusy(false);
      setSent(null);
    }
  };

  return (
    <section className="section card" aria-labelledby="denial-start">
      <h2 id="denial-start">{t.startTitle}</h2>
      <Alert tone="info">{t.samplesOnly}</Alert>
      <div className="denial-start">
        <div>
          <div className="field denial-kind">
            <label htmlFor="denial-kind">{t.kindTitle}</label>
            <select id="denial-kind" value={kind} disabled={busy} aria-describedby="denial-kind-hint" onChange={(e) => setKind(e.target.value as DenialChosenType)}>
              {CHOSEN_TYPES.map((k) => <option key={k} value={k}>{t.kind[k]}</option>)}
            </select>
            <p id="denial-kind-hint" className="field-hint">{t.kindHint[kind]}</p>
          </div>
          {!busy && (
            <FileDropzone
              limits={limits}
              text={{ drop: t.drop, choose: file ? t.chooseOther : t.choose, hint: options ? t.limits(types, size, options.max_pdf_pages) : `${types} · ${size}`, problem }}
              onSelect={(f, c) => {
                setFile(f);
                setCheck(c);
                setError(null);
                setCancelled(false);
                uploaded.current = null;
              }}
            />
          )}
          {options && !options.scans_readable && <Alert tone="warning">{t.noScans}</Alert>}
          {file && check && (
            <div className="selected-file" aria-live="polite">
              <p><strong>{file.name}</strong> <span className="muted">· {formatBytes(file.size)}</span></p>
              {check.ok ? <Preview file={file} alt={t.preview} none={t.noPreview} /> : <Alert tone="danger" title={t.badFile}>{check.problem && problem[check.problem]}</Alert>}
              {sent !== null ? (
                <>
                  <Stages current={sent < 100 ? 0 : 1} sent={sent} lang={lang} />
                  {/* Once everything is sent the server may already have stored it, so cancelling would promise too much. */}
                  {sent < 100 && <Button variant="secondary" onClick={() => stop.current?.abort()}>{t.cancelUpload}</Button>}
                </>
              ) : (
                <Button disabled={busy || !check.ok} busy={busy} onClick={() => void start()}>{t.upload}</Button>
              )}
            </div>
          )}
          {cancelled && <Alert tone="info">{t.cancelled}</Alert>}
          {error && <DenialError error={error.cause} lang={lang} onRetry={error.again} />}
          {usable.length > 0 && !busy && !file && (
            <div className="denial-existing">
              <div className="field">
                <label htmlFor="denial-existing">{t.orExisting}</label>
                <select id="denial-existing" value={existing} onChange={(e) => setExisting(e.target.value)}>
                  <option value="">{t.pick}</option>
                  {usable.map((d) => <option key={d.document_id} value={d.document_id}>{d.original_filename} ({formatDateTime(d.created_at)})</option>)}
                </select>
              </div>
              <Button variant="secondary" disabled={!existing} onClick={() => void start(existing)}>{t.useThis}</Button>
            </div>
          )}
        </div>
        <aside className="denial-before" aria-label={t.whatTitle}>
          <h3>{t.whatTitle}</h3>
          <ul>{t.what.map((w) => <li key={w}>{w}</li>)}</ul>
          {options && (
            <>
              <h3>{t.privacyTitle}</h3>
              <p>{t.privacy(options.retention_days)}</p>
            </>
          )}
          <p><strong>{t.noPromise}</strong></p>
        </aside>
      </div>
    </section>
  );
}
