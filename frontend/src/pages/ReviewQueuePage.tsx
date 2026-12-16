// IHSA 2.0 Phase 3 document review queue (support agents). Values the pipeline wasn't sure about, on
// documents linked to the agent's assigned cases. The page text is read on request (never stored) and
// shown next to the AI value. A decision is stored next to the AI value, never over it, and is not an
// approval or a denial of anything.
import { useEffect, useState } from "react";

import { CHECKLIST_STATUS_META, MetaBadge, REVIEW_DECISION_META } from "../components/status";
import { Alert, Button, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { useRequest } from "../hooks/useRequest";
import { formatDateTime, humanize } from "../lib/format";
import { documentReviewsService, documentsService, readinessService } from "../services";
import type { ReviewDecision, ReviewQueueItem } from "../types/api";
import { REVIEW_REASON_TEXT, confidenceText } from "./DocumentsPage";
import { ChecklistReport } from "./ReadinessPage";

/** IHSA 2.0 Phase 4: readiness checklist items on assigned cases that a person still has to check. */
function ReadinessItems() {
  const queue = useRequest((signal) => readinessService.reviewQueue(signal));
  const [open, setOpen] = useState<string | null>(null);
  const checklist = useRequest((signal) => readinessService.get(open ?? "", signal));
  useEffect(() => {
    void queue.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);
  useEffect(() => {
    if (open) void checklist.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load the chosen checklist
  }, [open]);
  const items = queue.state.status === "success" ? queue.state.data.items : [];
  return (
    <section className="section" aria-label="Readiness items to check">
      <h2>Readiness checklist items</h2>
      <p className="muted small">
        Items the readiness rules couldn't settle on checklists linked to your assigned cases. Your check is saved next to the
        computed status, which doesn't change.
      </p>
      {queue.state.status === "loading" && <LoadingState label="Loading checklist items…" />}
      {queue.state.status === "error" && <ErrorState error={queue.state.error} onRetry={() => void queue.run()} />}
      {queue.state.status === "success" && items.length === 0 && (
        <EmptyState title="No checklist items to check">Items appear here when a checklist is sent for review on one of your cases.</EmptyState>
      )}
      {items.length > 0 && (
        <div className="table-wrap">
          <table aria-label="Checklist items to check">
            <thead>
              <tr>
                <th scope="col">Item</th>
                <th scope="col">Status</th>
                <th scope="col">What to do</th>
                <th scope="col">Case</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={`${i.checklist_id}-${i.requirement_code}`} aria-current={i.checklist_id === open ? "true" : undefined}>
                  <td>
                    <button type="button" className="link-button" onClick={() => setOpen(i.checklist_id)}>
                      {i.requirement_code}
                    </button>
                    <span className="muted small"> {i.description}</span>
                    {i.contradiction_count > 0 && <span className="muted small"> · {i.contradiction_count} contradiction(s) in the packet</span>}
                  </td>
                  <td>
                    <MetaBadge meta={CHECKLIST_STATUS_META[i.item_status]} />
                  </td>
                  <td className="small">{i.next_step ?? "—"}</td>
                  <td>{i.case_numbers.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && checklist.state.status === "loading" && <LoadingState label="Loading checklist…" />}
      {open && checklist.state.status === "error" && <ErrorState error={checklist.state.error} />}
      {open && checklist.state.status === "success" && <ChecklistReport checklist={checklist.state.data} />}
      {open && (
        <Button variant="secondary" onClick={() => { setOpen(null); void queue.refresh(); }}>
          Close checklist and refresh the list
        </Button>
      )}
    </section>
  );
}

function Highlighted({ text, value }: { text: string; value: string | null }) {
  const at = value ? text.indexOf(value) : -1;
  if (!value || at < 0) return <p className="message-text read-text">{text}</p>;
  return (
    <p className="message-text read-text">
      {/* Plain text rendering: document content is never interpreted as HTML. */}
      {text.slice(0, at)}
      <mark>{value}</mark>
      {text.slice(at + value.length)}
    </p>
  );
}

function PageText({ item }: { item: ReviewQueueItem }) {
  const text = useRequest((signal) => documentsService.text(item.document_id, signal));
  useEffect(() => {
    void text.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read when another item is opened
  }, [item.item_id]);
  const pages = text.state.status === "success" ? text.state.data.pages : [];
  const shown = item.source_page ? pages.filter((p) => p.page_number === item.source_page) : pages.slice(0, 1);
  return (
    <section aria-label="Document page">
      <h3>{item.source_page ? `Page ${item.source_page}` : "First page"} of {item.filename}</h3>
      {text.state.status === "loading" && <LoadingState label="Reading the page…" />}
      {text.state.status === "error" && <ErrorState error={text.state.error} onRetry={() => void text.run()} />}
      {text.state.status === "success" && (
        <div className="review-text">
          {shown.length === 0 || !shown.some((p) => p.text) ? (
            <p className="muted">No text could be read on this page.</p>
          ) : (
            shown.map((p) => <Highlighted key={p.page_number} text={p.text} value={item.ai_value} />)
          )}
        </div>
      )}
      <p className="muted small">Read from the stored file just now; the text isn't saved.</p>
    </section>
  );
}

function DecisionForm({ item, onDone }: { item: ReviewQueueItem; onDone: (updated: ReviewQueueItem) => void }) {
  const [decision, setDecision] = useState<ReviewDecision>("CONFIRMED");
  const [value, setValue] = useState(item.ai_value ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const needsValue = decision === "CORRECTED" && !value.trim();

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const updated = await documentReviewsService.decide(item.item_id, {
        decision,
        reviewer_value: decision === "CORRECTED" ? value.trim() : null,
        note: note.trim() || null,
      });
      onDone(updated);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <fieldset className="field">
        <legend>Your check</legend>
        {(["CONFIRMED", "CORRECTED", "REJECTED"] as const).map((d) => (
          <label key={d} className="row">
            <input type="radio" name="decision" value={d} checked={decision === d} onChange={() => setDecision(d)} />
            {d === "CONFIRMED" ? "The value matches the page" : d === "CORRECTED" ? "The page shows a different value" : "The value is wrong or not on the page"}
          </label>
        ))}
      </fieldset>
      {decision === "CORRECTED" && (
        <div className="field">
          <label htmlFor="review-value">Value on the page</label>
          <input id="review-value" value={value} maxLength={500} onChange={(e) => setValue(e.target.value)} />
        </div>
      )}
      <div className="field">
        <label htmlFor="review-note">Note (optional)</label>
        <input id="review-note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </div>
      {Boolean(error) && <ErrorState error={error} />}
      <Button type="submit" busy={busy} disabled={needsValue}>
        Save check
      </Button>
    </form>
  );
}

function ItemPanel({ item, onDone }: { item: ReviewQueueItem; onDone: (updated: ReviewQueueItem) => void }) {
  return (
    <section className="card section" aria-label="Review item">
      <div className="two-col">
        <PageText item={item} />
        <div>
          <h3>{humanize(item.field_name)}</h3>
          <dl className="facts">
            <div>
              <dt>AI value</dt>
              <dd className="mono">{item.ai_value ?? "—"}</dd>
            </div>
            <div>
              <dt>Why it's here</dt>
              <dd>{REVIEW_REASON_TEXT[item.reason] ?? humanize(item.reason)}</dd>
            </div>
            <div>
              <dt>Confidence</dt>
              <dd>{confidenceText(item.ai_confidence) ?? "—"}</dd>
            </div>
            <div>
              <dt>Case</dt>
              <dd>{item.case_numbers.join(", ")}</dd>
            </div>
          </dl>
          {item.status === "RESOLVED" ? (
            <p>
              <MetaBadge meta={REVIEW_DECISION_META[item.decision ?? "CONFIRMED"]} />
              {item.reviewer_value && <span> · <span className="mono">{item.reviewer_value}</span></span>}
              {item.reviewed_at && <span className="muted small"> · {formatDateTime(item.reviewed_at)}</span>}
            </p>
          ) : (
            <DecisionForm key={item.item_id} item={item} onDone={onDone} />
          )}
        </div>
      </div>
    </section>
  );
}

export function ReviewQueuePage() {
  const [status, setStatus] = useState<"OPEN" | "RESOLVED">("OPEN");
  const [selected, setSelected] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const queue = useRequest((signal) => documentReviewsService.queue(status, signal));

  useEffect(() => {
    setSelected(null);
    void queue.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload when the filter changes
  }, [status]);

  const items = queue.state.status === "success" ? queue.state.data.items : [];
  const current = items.find((i) => i.item_id === selected) ?? null;

  return (
    <>
      <PageHeader
        title="Document review"
        description="Values the document reader wasn't sure about, and readiness items a person has to check, on your assigned cases."
      />
      <Alert tone="info">
        Your check is saved next to the AI value; neither replaces the other. It records what you saw on the page and is not an
        approval or a denial.
      </Alert>
      <div className="row section" role="group" aria-label="Show">
        <Button variant={status === "OPEN" ? "primary" : "secondary"} onClick={() => setStatus("OPEN")}>
          To check
        </Button>
        <Button variant={status === "RESOLVED" ? "primary" : "secondary"} onClick={() => setStatus("RESOLVED")}>
          Checked
        </Button>
      </div>
      {saved && (
        <Alert tone="success" title="Saved">
          {saved}
        </Alert>
      )}
      {current && (
        <ItemPanel
          item={current}
          onDone={(updated) => {
            setSaved(`Your check of ${humanize(updated.field_name)} in ${updated.filename} was saved.`);
            setSelected(null);
            void queue.refresh();
          }}
        />
      )}
      {queue.state.status === "loading" && <LoadingState label="Loading review items…" />}
      {queue.state.status === "error" && <ErrorState error={queue.state.error} onRetry={() => void queue.run()} />}
      {queue.state.status === "success" && items.length === 0 && (
        <EmptyState title={status === "OPEN" ? "Nothing to check" : "No checks yet"}>
          Items appear here when a document linked to one of your assigned cases has a value the reader wasn't sure about.
        </EmptyState>
      )}
      {items.length > 0 && (
        <div className="table-wrap section">
          <table aria-label="Review items">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Value</th>
                <th scope="col">Reason</th>
                <th scope="col">Confidence</th>
                <th scope="col">Case</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.item_id} aria-current={i.item_id === selected ? "true" : undefined}>
                  <td>
                    <button type="button" className="link-button" onClick={() => { setSaved(null); setSelected(i.item_id); }}>
                      {i.filename}
                    </button>
                    <span className="muted small"> · {humanize(i.field_name)}{i.source_page ? ` · page ${i.source_page}` : ""}</span>
                  </td>
                  <td className="mono">{i.ai_value ?? "—"}</td>
                  <td>{REVIEW_REASON_TEXT[i.reason] ?? humanize(i.reason)}</td>
                  <td>{confidenceText(i.ai_confidence) ?? "—"}</td>
                  <td>{i.case_numbers.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ReadinessItems />
    </>
  );
}
