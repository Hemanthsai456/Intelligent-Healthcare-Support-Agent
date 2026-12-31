// Two-step sign-in: scan the picture with an authenticator app, prove it with one code, keep the recovery codes.
import { useState, type FormEvent } from "react";

import { Alert, Button, ErrorState, TextField } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { accountService } from "../../services/account";
import type { TwoStepSetup } from "../../types/api";
import { useSession } from "./session";

function QrCode({ rows }: { rows: string[] }) {
  if (rows.length === 0) return null;
  const path = rows.flatMap((row, y) => [...row].map((cell, x) => (cell === "1" ? `M${x} ${y}h1v1h-1z` : ""))).join("");
  return (
    <svg className="qr" role="img" aria-label="QR code for your authenticator app" viewBox={`0 0 ${rows.length} ${rows.length}`} shapeRendering="crispEdges">
      <rect width="100%" height="100%" fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

export function CodeField({ value, onChange, recovery = false }: { value: string; onChange: (code: string) => void; recovery?: boolean }) {
  return (
    <TextField label={recovery ? "Code from the app, or a recovery code" : "Code from the app"} value={value} onChange={(e) => onChange(e.target.value.trim())}
      inputMode={recovery ? "text" : "numeric"} pattern={recovery ? "[0-9]{6}|[A-Za-z2-9]{5}-?[A-Za-z2-9]{5}" : "[0-9]{6}"}
      title={recovery ? "6 digits, or a recovery code such as abcde-fghjk" : "6 digits"} autoComplete="one-time-code" maxLength={11} required />
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = () => navigator.clipboard.writeText(codes.join("\n")).then(() => setCopied(true), () => setCopied(false));
  return (
    <>
      <Alert tone="success" title="Two-step sign-in is on">You were signed out everywhere else.</Alert>
      <h3>Save your recovery codes</h3>
      <p>Each one works once if you lose your phone. They are shown only now. Keep them somewhere other than your phone.</p>
      <ul className="recovery-codes" aria-label="Recovery codes">{codes.map((c) => <li key={c} className="mono">{c}</li>)}</ul>
      <div className="button-row">
        <Button onClick={onDone}>I saved them</Button>
        <Button variant="secondary" onClick={() => void copy()}>Copy the codes</Button>
      </div>
      <p role="status" className="small">{copied ? "Copied." : copied === false ? "Copying isn't allowed in this browser. Write them down instead." : ""}</p>
    </>
  );
}

export function TwoStep() {
  const { user, renew } = useSession();
  const { busy, error, run } = useSubmit();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState<TwoStepSetup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [stopping, setStopping] = useState(false);
  const on = user?.two_step_enabled ?? false;

  const reset = () => {
    setPassword("");
    setCode("");
    setSetup(null);
    setStopping(false);
  };
  const form = (work: () => Promise<void>) => (e: FormEvent) => {
    e.preventDefault();
    void run(work);
  };
  const start = form(async () => {
    setSetup(await accountService.startTwoStep(password));
    setPassword("");
  });
  const confirm = form(async () => {
    const result = await accountService.confirmTwoStep(code);
    setCodes(result.recovery_codes); // first, so they are never lost
    reset();
    await renew(result.session);
  });
  const stop = form(async () => {
    const session = await accountService.stopTwoStep(password, code);
    reset();
    await renew(session);
  });
  const passwordField = <TextField label="Your password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required minLength={8} maxLength={128} />;

  return (
    <>
      {codes && <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />}
      {!codes && !on && !setup && (
        <form onSubmit={start}>
          <p>After your password, you also type a code from an app on your phone. A stolen password is then not enough to get in. Any authenticator app works.</p>
          {passwordField}
          <Button type="submit" busy={busy}>Set up two-step sign-in</Button>
        </form>
      )}
      {!codes && !on && setup && (
        <form onSubmit={confirm}>
          <ol className="steps">
            <li>Open your authenticator app and add an account.</li>
            <li>
              {setup.qr_rows.length > 0 ? "Scan this picture, or type the key:" : "Type this key:"} <span className="mono secret">{setup.secret.match(/.{1,4}/g)?.join(" ")}</span>
              <QrCode rows={setup.qr_rows} />
            </li>
            <li>Type the 6 digits the app shows.</li>
          </ol>
          <CodeField value={code} onChange={setCode} />
          <div className="button-row">
            <Button type="submit" busy={busy}>Turn it on</Button>
            <Button variant="secondary" onClick={reset}>Cancel</Button>
          </div>
        </form>
      )}
      {!codes && on && (
        <>
          <p><strong>On.</strong> You need a code from your app each time you sign in. Recovery codes left: {user?.recovery_codes_left}.</p>
          {(user?.recovery_codes_left ?? 8) <= 2 && <Alert tone="warning" title="Few recovery codes left">Turn two-step sign-in off and on again to get new ones.</Alert>}
          {!stopping && <Button variant="secondary" onClick={() => setStopping(true)}>Turn it off</Button>}
          {stopping && (
            <form onSubmit={stop}>
              {passwordField}
              <CodeField value={code} onChange={setCode} recovery />
              <div className="button-row">
                <Button type="submit" variant="danger" busy={busy}>Turn off two-step sign-in</Button>
                <Button variant="secondary" onClick={reset}>Keep it on</Button>
              </div>
            </form>
          )}
        </>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </>
  );
}
