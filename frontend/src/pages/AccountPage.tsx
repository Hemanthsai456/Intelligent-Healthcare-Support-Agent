// The signed-in user's own account: who they are, their password and two-step sign-in.
import { PageHeader } from "../components/ui";
import { ChangePasswordForm } from "../features/auth/ChangePasswordForm";
import { useSession } from "../features/auth/session";
import { TwoStep } from "../features/auth/TwoStep";
import { humanize } from "../lib/format";

export function AccountPage() {
  const { user } = useSession();
  if (!user) return null;
  return (
    <>
      <PageHeader title="My account" description={`${user.display_name} · ${user.email} · ${humanize(user.role)}`} />
      <div className="two-col">
        <section className="card" aria-labelledby="password-heading">
          <h2 id="password-heading">Password</h2>
          <ChangePasswordForm />
        </section>
        <section className="card" aria-labelledby="two-step-heading">
          <h2 id="two-step-heading">Two-step sign-in</h2>
          <TwoStep />
        </section>
      </div>
    </>
  );
}

/** Shown instead of the app while the password is one that an administrator chose. */
export function ChooseOwnPasswordPage() {
  const { user, signOut } = useSession();
  return (
    <div className="login-page">
      <main className="login-card">
        <p className="wordmark wordmark-dark">IHSA</p>
        <h1>Choose your own password</h1>
        <p>Hello {user?.display_name}. An administrator gave you a first password. Replace it to continue, so that only you know it.</p>
        <ChangePasswordForm currentLabel="Password you were given" />
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => void signOut()}>Sign out</button>
      </main>
    </div>
  );
}
