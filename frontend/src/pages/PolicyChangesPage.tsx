// IHSA 2.0 Phase 5: what changed between two versions of a plan document, and which documentation
// requirements a reviewer should re-check. The comparison only lists changes; a person decides what they mean.
import { useEffect, useState } from "react";

import { Alert, Button, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge, type BadgeTone } from "../components/ui";
import { useRequest } from "../hooks/useRequest";
import { formatDate } from "../lib/format";
import { knowledgeService } from "../services";
import type { RequirementImpactStatus, StatementOp, VersionComparison, VersionedDocument } from "../types/api";

const OP: Record<StatementOp, { label: string; tone: BadgeTone; icon: string }> = {
  ADDED: { label: "Added", tone: "success", icon: "+" },
  REMOVED: { label: "Removed", tone: "danger", icon: "−" },
  REWORDED: { label: "Changed", tone: "warning", icon: "~" },
};

const IMPACT: Record<RequirementImpactStatus, { label: string; tone: BadgeTone; icon: string; help: string }> = {
  NEW_IN_VERSION: { label: "New in this version", tone: "warning", icon: "!", help: "Its wording isn't in the older version." },
  IN_CHANGED_SECTION: { label: "Section changed", tone: "warning", icon: "~", help: "It sits in a section that changed." },
  NOT_FOUND_IN_NEW_VERSION: { label: "Not found in new version", tone: "danger", icon: "?", help: "Its wording no longer appears." },
  UNCHANGED: { label: "Unchanged", tone: "neutral", icon: "=", help: "Its section did not change." },
};

const dated = (d: string | null) => (d ? `effective ${formatDate(d)}` : "effective date not stated");

function Comparison({ data }: { data: VersionComparison }) {
  const [showUnchanged, setShowUnchanged] = useState(false);
  const changed = data.sections.filter((s) => s.status !== "UNCHANGED");
  const toReview = data.requirements.filter((r) => r.status !== "UNCHANGED");
  return (
    <div>
      <p>
        <strong>Version {data.from_version.version}</strong> ({dated(data.from_version.effective_date)}) →{" "}
        <strong>version {data.to_version.version}</strong> ({dated(data.to_version.effective_date)})
      </p>
      <Alert tone="info" title="For a person to review">
        {data.note}
      </Alert>

      <section className="card">
        <h2>Documentation requirements to re-check</h2>
        {toReview.length === 0 ? (
          <p className="muted">No documentation requirement sits in changed text.</p>
        ) : (
          <p>
            {toReview.length} of {data.requirements.length} requirements are in new or changed text.{" "}
            {data.checklists_on_from_version > 0
              ? `${data.checklists_on_from_version} readiness checklist(s) were built from version ${data.from_version.version}; that is ${data.checklist_items_to_review} checklist item(s) to look at again.`
              : `No readiness checklist you can see was built from version ${data.from_version.version}.`}
          </p>
        )}
        {data.requirements.length > 0 && (
          <div className="table-wrap"><table>
            <thead>
              <tr><th scope="col">Requirement</th><th scope="col">Procedure</th><th scope="col">Status</th><th scope="col">Section</th></tr>
            </thead>
            <tbody>
              {data.requirements.map((r) => (
                <tr key={`${r.procedure_code}-${r.requirement_code}`}>
                  <td><strong>{r.requirement_code}</strong> {r.description}</td>
                  <td>{r.procedure_code}</td>
                  <td title={IMPACT[r.status].help}><StatusBadge {...IMPACT[r.status]} /></td>
                  <td>{r.section ?? <span className="muted">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </section>

      <section className="card">
        <h2>What changed</h2>
        <p className="muted small">
          {changed.length} of {data.sections.length} sections differ. The comparison is word-for-word: a sentence reworded
          without a change in meaning still shows, and changes inside tables or images are not detected.
        </p>
        <label className="check-row">
          <input type="checkbox" checked={showUnchanged} onChange={(e) => setShowUnchanged(e.target.checked)} />
          <span>Show unchanged sections</span>
        </label>
        {data.sections.filter((s) => showUnchanged || s.status !== "UNCHANGED").map((s) => (
          <article key={s.heading} className="plan-section">
            <h3>{s.heading} <span className="muted small">({s.status.toLowerCase()})</span></h3>
            {s.changes.length === 0 && <p className="muted small">No changes.</p>}
            <ul className="change-list">
              {s.changes.map((c, i) => (
                <li key={i}>
                  <StatusBadge {...OP[c.op]} />{" "}
                  {c.op === "REWORDED" ? (
                    <>
                      <del>{c.before}</del> → <ins>{c.after}</ins>
                    </>
                  ) : c.op === "ADDED" ? (
                    <ins>{c.after}</ins>
                  ) : (
                    <del>{c.before}</del>
                  )}
                </li>
              ))}
            </ul>
          </article>
        ))}
      </section>
    </div>
  );
}

export function PolicyChangesPage() {
  const list = useRequest((signal) => knowledgeService.versions(signal));
  const compare = useRequest((signal, doc: VersionedDocument, from: string, to: string) =>
    knowledgeService.compare(doc.document_key, { from_version: from, to_version: to }, signal),
  );
  const [selected, setSelected] = useState<VersionedDocument | null>(null);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  useEffect(() => {
    void list.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);

  const pick = (doc: VersionedDocument) => {
    const versions = doc.versions;
    const newest = versions[versions.length - 1]?.version ?? "";
    const previous = versions[versions.length - 2]?.version ?? "";
    setSelected(doc);
    setFrom(previous);
    setTo(newest);
    void compare.run(doc, previous, newest);
  };

  const documents = list.state.status === "success" ? list.state.data : null;
  return (
    <div>
      <PageHeader
        title="Policy changes"
        description="Compare two versions of a plan document and see which documentation requirements sit in changed text."
      />
      {list.state.status === "loading" && <LoadingState />}
      {list.state.status === "error" && <ErrorState error={list.state.error} onRetry={() => void list.run()} />}
      {documents?.length === 0 && <EmptyState title="No document has more than one version yet" />}
      {documents && documents.length > 0 && (
        <div className="plan-documents">
          <nav aria-label="Documents with versions" className="plan-document-list">
            <ul>
              {documents.map((d) => (
                <li key={d.document_key}>
                  <button
                    type="button"
                    className={`recent-item ${selected?.document_key === d.document_key ? "active" : ""}`}
                    aria-current={selected?.document_key === d.document_key ? "true" : undefined}
                    onClick={() => pick(d)}
                  >
                    <span className="recent-title">{d.title}</span>
                    <span className="muted small">{d.versions.map((v) => `v${v.version}`).join(", ")}</span>
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          <div>
            {!selected && <p className="muted">Choose a document to compare its versions.</p>}
            {selected && (
              <form
                className="inline-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void compare.run(selected, from, to);
                }}
              >
                <label className="field">
                  <span>From version</span>
                  <select value={from} onChange={(e) => setFrom(e.target.value)}>
                    {selected.versions.map((v) => <option key={v.version} value={v.version}>{v.version}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span>To version</span>
                  <select value={to} onChange={(e) => setTo(e.target.value)}>
                    {selected.versions.map((v) => <option key={v.version} value={v.version}>{v.version}</option>)}
                  </select>
                </label>
                <Button type="submit" variant="secondary">Compare</Button>
              </form>
            )}
            {selected && compare.state.status === "loading" && <LoadingState />}
            {selected && compare.state.status === "error" && (
              <ErrorState error={compare.state.error} onRetry={() => void compare.run(selected, from, to)} />
            )}
            {selected && compare.state.status === "success" && <Comparison data={compare.state.data} />}
          </div>
        </div>
      )}
    </div>
  );
}
