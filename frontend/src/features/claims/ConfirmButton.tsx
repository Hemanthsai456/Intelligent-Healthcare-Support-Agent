// A button for something that can't be undone: it asks once more before it acts.
import { useState } from "react";

import { Button, ErrorState } from "../../components/ui";
import { useSubmit } from "../../hooks/useSubmit";

export function ConfirmButton({ label, question, yes, onConfirm }: {
  label: string; question: string; yes: string; onConfirm: () => Promise<void>;
}) {
  const [asking, setAsking] = useState(false);
  const { busy, error, run } = useSubmit();
  return (
    <div className="claim-block claim-actions">
      {!asking && <Button variant="secondary" onClick={() => setAsking(true)}>{label}</Button>}
      {asking && (
        <>
          <p>{question}</p>
          <Button variant="danger" busy={busy} onClick={() => void run(onConfirm)}>{yes}</Button>
          <Button variant="secondary" onClick={() => setAsking(false)}>Keep it</Button>
        </>
      )}
      {Boolean(error) && <ErrorState error={error} />}
    </div>
  );
}
