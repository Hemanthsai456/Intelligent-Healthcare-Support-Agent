// Health standard format (FHIR): download a record, or send a claim file from the clinic's own system.
import { useId, useState, type ChangeEvent } from "react";

import { Alert, Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { exampleClaim, fhirService, saveJson, type FhirIssue, type FhirResource } from "../../services/fhir";
import { today } from "./CoverageCheck";

const MAX_BYTES = 192 * 1024; // the server's limit

export function FhirDownload({ name, load, children = "Download as FHIR" }: { name: string; load: () => Promise<FhirResource>; children?: string }) {
  const { busy, error, run } = useSubmit();
  return (
    <div className="small">
      <Button variant="secondary" className="btn-sm" busy={busy} onClick={() => run(async () => saveJson(await load(), `${name}.fhir.json`))}>{children}</Button>
      {Boolean(error) && <ErrorState error={error} />}
    </div>
  );
}

export function RecordDownload({ number }: { number: string }) {
  return <FhirDownload key={number} name={number} load={() => fhirService.record(number)} />;
}

function Issues({ issues }: { issues: FhirIssue[] }) {
  const errors = issues.filter((i) => i.severity === "error" || i.severity === "fatal");
  const warnings = issues.filter((i) => i.severity === "warning");
  const facts = issues.filter((i) => i.severity === "information");
  const lines = (rows: FhirIssue[]) => (
    <ul>
      {rows.map((i, n) => <li key={n}>{i.details.text}{i.expression && <> <span className="mono muted small">{i.expression[0]}</span></>}</li>)}
    </ul>
  );
  return (
    <>
      {errors.length > 0
        ? <Alert tone="danger" title="This file can't be sent">{lines(errors)}</Alert>
        : <Alert tone="success" title="Ready to send">{facts.map((i) => i.details.text).join(" ")}</Alert>}
      {warnings.length > 0 && <Alert tone="warning" title="Please note">{lines(warnings)}</Alert>}
    </>
  );
}

/** Choosing a file only checks it; nothing is saved until the claim is sent. */
export function FhirImport({ onSent }: { onSent: (claimNumber: string) => void }) {
  const id = useId();
  const { busy, error, run } = useSubmit();
  const [problem, setProblem] = useState<string | null>(null);
  const [checked, setChecked] = useState<{ claim: unknown; issues: FhirIssue[] } | null>(null);

  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    setChecked(null);
    setProblem(null);
    if (!file) return;
    if (file.size > MAX_BYTES) return setProblem("The file is too large for one claim.");
    run(async () => {
      let claim: unknown;
      try {
        claim = JSON.parse(await file.text());
      } catch {
        return setProblem("This isn't a JSON file.");
      }
      if (typeof claim !== "object" || claim === null || Array.isArray(claim)) return setProblem("This isn't a FHIR Claim.");
      setChecked({ claim, issues: (await fhirService.check(claim)).issue });
    });
  };
  const ready = checked !== null && !checked.issues.some((i) => i.severity === "error" || i.severity === "fatal");
  return (
    <section className="card section" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>Import a claim file</h2>
      <p className="muted small">For a clinic whose own system writes claims in the health standard format (HL7 FHIR R4, JSON).</p>
      <div className="field">
        <label htmlFor={`${id}-file`}>FHIR claim file</label>
        <input id={`${id}-file`} type="file" accept=".json,application/json,application/fhir+json" disabled={busy} onChange={choose} />
      </div>
      {problem && <Alert tone="danger" title="This file can't be used">{problem}</Alert>}
      {checked && <Issues issues={checked.issues} />}
      {Boolean(error) && <ErrorState error={error} />}
      <div className="button-row">
        {ready && <Button busy={busy} onClick={() => run(async () => onSent(String((await fhirService.send(checked.claim)).id)))}>Send claim</Button>}
        <Button variant="ghost" className="btn-sm" onClick={() => saveJson(exampleClaim(today()), "example-claim.fhir.json")}>Download an example file</Button>
      </div>
    </section>
  );
}
