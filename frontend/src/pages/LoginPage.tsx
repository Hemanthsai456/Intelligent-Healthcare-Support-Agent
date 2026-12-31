import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { HOME_BY_ROLE } from "../app/navigation";
import { Alert, Button, ErrorState, TextField } from "../components/ui";
import { useSession } from "../features/auth/session";
import { CodeField } from "../features/auth/TwoStep";
import { useSubmit } from "../hooks/useSubmit";
import { describeError, isApiError } from "../lib/errors";
import { accountService } from "../services/account";

function ForgotPassword({ initial, onBack }: { initial: string; onBack: () => void }) {
  const [email, setEmail] = useState(initial);
  const [sent, setSent] = useState(false);
  const { busy, error, run } = useSubmit();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await accountService.askForHelp(email.trim());
      setSent(true);
    });
  };
  return (
    <form onSubmit={submit}>
      <h2>Forgot your password?</h2>
      {sent ? (
        <Alert tone="success" title="Request received">
          If this account can be reset, an administrator has been told. They check that it's you and give you a temporary password.
        </Alert>
      ) : (
        <>
          <p>An administrator will be asked to give you a temporary password. This prototype sends no email.</p>
          <TextField label="Email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <Button type="submit" busy={busy} className="btn-block">Ask for a new password</Button>
        </>
      )}
      {Boolean(error) && <ErrorState error={error} />}
      <button type="button" className="btn btn-ghost btn-sm" onClick={onBack}>Back to sign in</button>
    </form>
  );
}

export function LoginPage() {
  const { status, user, signIn } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [askCode, setAskCode] = useState(false);
  const [code, setCode] = useState("");
  const [forgot, setForgot] = useState(false);

  const startAgain = () => {
    setAskCode(false);
    setCode("");
    setPassword("");
    setFailure(null);
  };

  if (status === "signed_in" && user) return <Navigate to={HOME_BY_ROLE[user.role]} replace />;

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const next: typeof errors = {};
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) next.email = "Enter a valid email address.";
    if (password.length < 8) next.password = "Passwords are at least 8 characters.";
    setErrors(next);
    setFailure(null);
    if (Object.keys(next).length) return;

    setBusy(true);
    try {
      const me = await signIn(email.trim(), password, askCode ? code : undefined);
      const from = (location.state as { from?: string } | null)?.from;
      // Only same-app paths: "//host" would be a protocol-relative (cross-origin) URL.
      const safeFrom = from && from.startsWith("/") && !from.startsWith("//") && from !== "/login" ? from : null;
      navigate(safeFrom ?? HOME_BY_ROLE[me.role], { replace: true });
    } catch (error) {
      const reason = isApiError(error) ? error.code : "";
      setCode("");
      if (reason === "SECOND_STEP_REQUIRED") {
        setAskCode(true);
        return;
      }
      if (reason === "INVALID_SIGN_IN_CODE") {
        setFailure("That code isn't right, or it was already used. Wait for the next one.");
        return;
      }
      setPassword("");
      setAskCode(false);
      setFailure(
        reason === "TEMPORARY_PASSWORD_EXPIRED" ? "This temporary password has expired. Ask for a new one."
          : isApiError(error) && error.status === 401 ? "Email or password is incorrect." : describeError(error).message,
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <main className="login-card">
        <p className="wordmark wordmark-dark">IHSA</p>
        <h1>Sign in</h1>
        <p className="muted">
          Intelligent Healthcare Support Agent — an internship prototype. Not an Evernorth product.
        </p>
        {params.get("expired") === "1" && status !== "signed_in" && (
          <Alert tone="warning" title="Your session ended">
            Please sign in again to continue.
          </Alert>
        )}
        {failure && <Alert tone="danger" title="Sign-in failed">{failure}</Alert>}
        {forgot && <ForgotPassword initial={email} onBack={() => setForgot(false)} />}
        {!forgot && askCode && (
          <form onSubmit={onSubmit}>
            <p>Your password is right. Now type the 6 digits your authenticator app shows, or one of your recovery codes.</p>
            <CodeField value={code} onChange={setCode} recovery />
            <Button type="submit" busy={busy} className="btn-block">{busy ? "Signing in…" : "Continue"}</Button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={startAgain}>Start again</button>
            <p className="muted small">Lost your phone and your recovery codes? Ask an administrator to turn two-step sign-in off.</p>
          </form>
        )}
        {!forgot && !askCode && <form onSubmit={onSubmit} noValidate>
          <TextField
            label="Email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            error={errors.email}
            required
          />
          <div className="password-row">
            <TextField
              label="Password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              error={errors.password}
              required
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-pressed={showPassword}
              onClick={() => setShowPassword((s) => !s)}
            >
              {showPassword ? "Hide password" : "Show password"}
            </button>
          </div>
          <Button type="submit" busy={busy} className="btn-block">
            {busy ? "Signing in…" : "Sign in"}
          </Button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setForgot(true); setFailure(null); }}>Forgot your password?</button>
        </form>}
        <p className="muted small">Demo accounts are created by the backend seed script; see backend/README.md.</p>
      </main>
    </div>
  );
}
