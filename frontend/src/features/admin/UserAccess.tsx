// What an administrator can do for one user: block, unblock, new password, two-step sign-in off.
import { useEffect, useRef, useState } from "react";

import { Alert, Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { formatDateTime } from "../../lib/format";
import { accountService } from "../../services/account";
import type { ManagedUser, TemporaryPassword } from "../../types/api";

type Ask = "BLOCK" | "RESET" | "TURN_OFF_TWO_STEP";

export function UserAccess({ user, onChanged, onClose }: { user: ManagedUser; onChanged: () => void; onClose: () => void }) {
  const [ask, setAsk] = useState<Ask | null>(null);
  const [given, setGiven] = useState<TemporaryPassword | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const { busy, error, run } = useSubmit();
  const heading = useRef<HTMLHeadingElement>(null);
  const blocked = user.account_status === "DISABLED";
  const cases = user.open_case_count;

  useEffect(() => {
    heading.current?.focus();
    heading.current?.scrollIntoView?.({ block: "nearest" });
  }, []);

  const act = (action: Ask | "UNBLOCK") => void run(async () => {
    setGiven(null);
    setDone(null);
    if (action === "RESET") setGiven(await accountService.resetPassword(user.id));
    else await accountService.changeAccess(user.id, action);
    setDone({ BLOCK: "Blocked. They were signed out at once.", UNBLOCK: "Unblocked. They can sign in again.",
      TURN_OFF_TWO_STEP: "Two-step sign-in is off. They can set it up again.", RESET: "" }[action]);
    setAsk(null);
    onChanged();
  });
  const questions: Record<Ask, { text: string; yes: string }> = {
    BLOCK: { text: `${user.display_name} is signed out at once and can't sign in until you unblock them. Nothing is deleted.`, yes: "Block now" },
    RESET: { text: "Their old password stops working and they are signed out. Make sure you are talking to the right person.", yes: "Create temporary password" },
    TURN_OFF_TWO_STEP: { text: "Do this only if they lost their phone and their recovery codes, and you are sure who they are.", yes: "Turn it off" },
  };

  return (
    <section className="card section" aria-labelledby="access-heading">
      <div className="card-head">
        <h2 id="access-heading" ref={heading} tabIndex={-1}>{user.display_name}</h2>
        <Button variant="secondary" className="btn-sm" onClick={onClose}>Close</Button>
      </div>
      <p className="muted"><span className="mono">{user.email}</span> · {blocked ? "Blocked" : "Active"} · Two-step sign-in {user.two_step_enabled ? "on" : "off"}</p>
      {blocked && cases > 0 && (
        <Alert tone="warning" title={`${cases} support ${cases === 1 ? "case waits" : "cases wait"} for this agent`}>Give them to another agent in Admin dashboard → Cases.</Alert>
      )}
      {!ask && (
        <div className="button-row">
          {blocked ? <Button busy={busy} onClick={() => act("UNBLOCK")}>Unblock</Button> : <Button variant="danger" onClick={() => setAsk("BLOCK")}>Block</Button>}
          {!blocked && <Button variant="secondary" onClick={() => setAsk("RESET")}>Reset password</Button>}
          {user.two_step_enabled && <Button variant="secondary" onClick={() => setAsk("TURN_OFF_TWO_STEP")}>Turn off two-step sign-in</Button>}
        </div>
      )}
      {ask && (
        <>
          <p>{questions[ask].text}</p>
          <div className="button-row">
            <Button variant={ask === "RESET" ? "primary" : "danger"} busy={busy} onClick={() => act(ask)}>{questions[ask].yes}</Button>
            <Button variant="secondary" onClick={() => setAsk(null)}>Cancel</Button>
          </div>
        </>
      )}
      {done && <Alert tone="success" title={done} />}
      {given && (
        <Alert tone="success" title="Temporary password">
          <p><strong className="mono secret">{given.temporary_password}</strong></p>
          <p>Give it to {user.display_name} yourself. It is shown only now and works until {formatDateTime(given.expires_at)}. They choose their own when they sign in.</p>
        </Alert>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </section>
  );
}
