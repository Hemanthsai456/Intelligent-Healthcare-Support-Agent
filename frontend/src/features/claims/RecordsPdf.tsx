// Records as a PDF to read, print or share: a member's own, or one claim or request for the clinic and the insurer.
import { Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { saveFile } from "../../lib/save-file";
import { authorizationsService } from "../../services/authorizations";
import { claimOperationsService, type ClaimDesk } from "../../services/claim-operations";

function PdfButton({ label, name, load }: { label: string; name: string; load: () => Promise<Blob> }) {
  const { busy, error, run } = useSubmit();
  return (
    <div className="small">
      <Button variant="secondary" className="btn-sm" busy={busy} onClick={() => run(async () => saveFile(await load(), `${name}.pdf`))}>{label}</Button>
      {Boolean(error) && <ErrorState error={error} />}
    </div>
  );
}

export function RecordsPdf({ member }: { member: string }) {
  return <PdfButton label="Download my records (PDF)" name={`my-records-${member}`} load={claimOperationsService.recordsPdf} />;
}

export function DeskClaimPdf({ desk, number }: { desk: ClaimDesk; number: string }) {
  return <PdfButton key={number} label="Download this claim (PDF)" name={number} load={() => claimOperationsService.deskPdf(desk, number)} />;
}

export function DeskAuthorizationPdf({ desk, number }: { desk: ClaimDesk; number: string }) {
  return <PdfButton key={number} label="Download this request (PDF)" name={number} load={() => authorizationsService.deskPdf(desk, number)} />;
}

/** For a denied claim the server writes the denial notice, which "Denial help" can read. */
export function ClaimPdf({ number, denied }: { number: string; denied: boolean }) {
  return <PdfButton key={number} label={denied ? "Download the denial notice (PDF)" : "Download this claim (PDF)"} name={denied ? `denial-notice-${number}` : number} load={() => claimOperationsService.claimPdf(number)} />;
}

export function AuthorizationPdf({ number }: { number: string }) {
  return <PdfButton label="Download this request (PDF)" name={number} load={() => authorizationsService.pdf(number)} />;
}
