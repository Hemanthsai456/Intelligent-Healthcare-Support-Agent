// The two amounts a claims processor sets when paying a claim, directly or after an appeal.
import { TextField } from "../../components/ui";
import { money } from "./parts";

export function PaymentFields({ billed, allowed, share, onAllowed, onShare }: {
  billed: string | null; allowed: string; share: string; onAllowed: (value: string) => void; onShare: (value: string) => void;
}) {
  const planPays = Number(allowed) - Number(share);
  return (
    <div className="claim-fields">
      <TextField label="Allowed amount (USD)" type="number" min="0" step="0.01" max={billed ?? undefined} value={allowed} onChange={(e) => onAllowed(e.target.value)} required />
      <TextField label="Member's share (USD)" type="number" min="0" step="0.01" max={allowed || undefined} value={share} onChange={(e) => onShare(e.target.value)} required />
      <p>Plan pays <strong>{planPays >= 0 ? money(String(planPays)) : "—"}</strong></p>
    </div>
  );
}
