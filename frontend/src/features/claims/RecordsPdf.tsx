// All of the member's own records as a PDF to read, print or share.
import { Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";
import { saveFile } from "../../lib/save-file";
import { claimOperationsService } from "../../services/claim-operations";

export function RecordsPdf({ member }: { member: string }) {
  const { busy, error, run } = useSubmit();
  return (
    <div className="small">
      <Button variant="secondary" className="btn-sm" busy={busy} onClick={() => run(async () => saveFile(await claimOperationsService.recordsPdf(), `my-records-${member}.pdf`))}>
        Download my records (PDF)
      </Button>
      {Boolean(error) && <ErrorState error={error} />}
    </div>
  );
}
