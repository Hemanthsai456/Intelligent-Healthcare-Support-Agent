import { useState, type FormEvent } from "react";

import { Alert, Button, ErrorState, TextField } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { accountService } from "../../services/account";
import { useSession } from "./session";

const MIN = 12;

export function ChangePasswordForm({ currentLabel = "Current password" }: { currentLabel?: string }) {
  const { renew } = useSession();
  const { busy, error, run } = useSubmit();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [show, setShow] = useState(false);
  const [saved, setSaved] = useState(false);
  const type = show ? "text" : "password";
  const tooShort = next.length > 0 && next.length < MIN;
  const different = again.length > 0 && again !== next;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (next.length < MIN || again !== next) return;
    setSaved(false);
    void run(async () => {
      const session = await accountService.changePassword(current, next);
      setCurrent("");
      setNext("");
      setAgain("");
      setSaved(true);
      await renew(session);
    });
  };

  return (
    <form onSubmit={submit}>
      <TextField label={currentLabel} type={type} value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required minLength={8} maxLength={128} />
      <TextField label="New password" hint={`At least ${MIN} characters, without your name. Several unrelated words work well.`} type={type} value={next}
        onChange={(e) => setNext(e.target.value)} error={tooShort ? `Use at least ${MIN} characters.` : null} autoComplete="new-password" required maxLength={128} />
      <TextField label="New password again" type={type} value={again} onChange={(e) => setAgain(e.target.value)}
        error={different ? "The two new passwords are different." : null} autoComplete="new-password" required maxLength={128} />
      <label className="check-row"><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show passwords</label>
      <Button type="submit" busy={busy}>Change password</Button>
      {saved && <Alert tone="success" title="Password changed">You were signed out everywhere else.</Alert>}
      {Boolean(error) && <ErrorState error={error} />}
    </form>
  );
}
