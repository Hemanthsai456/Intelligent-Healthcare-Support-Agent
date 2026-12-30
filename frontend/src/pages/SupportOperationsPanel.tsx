// IHSA 2.0 Phase 9: support and document operations (roadmap 3.8). Everything comes from
// GET /admin/support-operations (database aggregates). Snapshot figures describe the moment the page loaded;
// period figures cover the chosen dates. A median over fewer than 3 records is withheld and shown as "—"
// with its sample size, never as 0.
import { useEffect } from "react";

import { ErrorState, LoadingState } from "../components/ui";
import { useRequest } from "../hooks/useRequest";
import { formatDateTime, humanize } from "../lib/format";
import { adminService } from "../services";
import type { Percentiles, SupportOperations } from "../types/api";

const dash = (v: number | null | undefined, unit = "") => (v === null || v === undefined ? "—" : `${v}${unit}`);
const AGES: [keyof SupportOperations["backlog"]["by_age"], string][] = [
  ["under_1_day", "Under 1 day"],
  ["1_to_3_days", "1–3 days"],
  ["3_to_7_days", "3–7 days"],
  ["7_to_14_days", "7–14 days"],
  ["over_14_days", "Over 14 days"],
];

function Pct({ p, unit }: { p: Percentiles; unit: string }) {
  return (
    <>
      {dash(p.p50, unit)} / {dash(p.p90, unit)} <span className="muted small">(n = {p.sample_size})</span>
    </>
  );
}

function Rate({ n, of, pct }: { n: number; of: number; pct: number | null }) {
  return (
    <>
      {n} of {of} <span className="muted small">({dash(pct, "%")})</span>
    </>
  );
}

function Report({ o }: { o: SupportOperations }) {
  const d = o.documents;
  const r = o.rework;
  const n = o.denial_notices;
  return (
    <>
      <div className="grid-2">
        <section className="card" aria-label="Backlog ageing">
          <h3>Backlog ageing (now)</h3>
          <p className="muted small">
            {o.backlog.open_work} open cases, {o.backlog.unassigned} not yet taken. Oldest:{" "}
            {dash(o.backlog.oldest_open_hours, " h")}.
          </p>
          <table>
            <thead>
              <tr>
                <th scope="col">Age since created</th>
                <th scope="col" className="num">Open cases</th>
              </tr>
            </thead>
            <tbody>
              {AGES.map(([k, label]) => (
                <tr key={k}>
                  <th scope="row">{label}</th>
                  <td className="num">{o.backlog.by_age[k]}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small">
            Not updated for more than {o.backlog.idle_over_days} days: <strong>{o.backlog.idle}</strong>
          </p>
        </section>
        <section className="card" aria-label="Workload by agent">
          <h3>Workload by agent (now)</h3>
          {o.workload.length === 0 ? (
            <p className="muted">No active support agents.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th scope="col">Agent</th>
                  <th scope="col" className="num">Open cases</th>
                  <th scope="col">By status</th>
                  <th scope="col" className="num">Oldest (h)</th>
                </tr>
              </thead>
              <tbody>
                {o.workload.map((w) => (
                  <tr key={w.agent}>
                    <th scope="row">{w.agent}</th>
                    <td className="num">{w.total}</td>
                    <td className="small">
                      {Object.entries(w.by_status).map(([s, n]) => `${humanize(s)}: ${n}`).join(", ") || "—"}
                    </td>
                    <td className="num">{dash(w.oldest_hours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
      <section className="card section" aria-label="Timing">
        <h3>Timing (period)</h3>
        <dl className="facts">
          <div>
            <dt>Hours to first assignment, median / 90th percentile</dt>
            <dd>
              <Pct p={o.timing.hours_to_first_assignment} unit=" h" />
            </dd>
          </div>
          <div>
            <dt>Hours to resolution, median / 90th percentile</dt>
            <dd>
              <Pct p={o.timing.hours_to_resolution} unit=" h" />
            </dd>
          </div>
          <div>
            <dt>Reopened after resolution</dt>
            <dd>{o.timing.reopened}</dd>
          </div>
        </dl>
        {Object.keys(o.timing.hours_to_resolution_by_category).length > 0 && (
          <table>
            <thead>
              <tr>
                <th scope="col">Category</th>
                <th scope="col">Hours to resolution, median / 90th</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(o.timing.hours_to_resolution_by_category).map(([cat, p]) => (
                <tr key={cat}>
                  <th scope="row">{humanize(cat)}</th>
                  <td>
                    <Pct p={p} unit=" h" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <div className="grid-2">
        <section className="card" aria-label="Document processing">
          <h3>Document processing (period)</h3>
          <dl className="facts">
            <div>
              <dt>Analyses failed</dt>
              <dd>
                <Rate n={d.failed} of={d.finished_jobs} pct={d.failure_rate_pct} />
              </dd>
            </div>
            <div>
              <dt>Unreadable pages found</dt>
              <dd>
                <Rate n={d.unreadable} of={d.analysed} pct={d.unreadable_rate_pct} />
              </dd>
            </div>
            <div>
              <dt>Poor quality</dt>
              <dd>
                <Rate n={d.poor_quality} of={d.analysed} pct={d.poor_quality_rate_pct} />
              </dd>
            </div>
            <div>
              <dt>Same text as an earlier upload</dt>
              <dd>
                <Rate n={d.duplicate_text} of={d.analysed} pct={d.duplicate_text_rate_pct} />
              </dd>
            </div>
            <div>
              <dt>Processing time, text layer (median / 90th)</dt>
              <dd>
                <Pct p={d.processing_ms_text_layer} unit=" ms" />
              </dd>
            </div>
            <div>
              <dt>Processing time, with OCR (median / 90th)</dt>
              <dd>
                <Pct p={d.processing_ms_ocr} unit=" ms" />
              </dd>
            </div>
            <div>
              <dt>Manual review volume</dt>
              <dd>
                {d.review_items.open} open and {d.review_items.resolved} resolved field reviews;{" "}
                {d.checklist_items_for_manual_review} checklist items for manual review
              </dd>
            </div>
          </dl>
        </section>
        <section className="card" aria-label="Avoidable rework">
          <h3>Avoidable rework (period)</h3>
          <dl className="facts">
            <div>
              <dt>Same file uploaded again</dt>
              <dd>
                <Rate n={r.same_file_uploaded_again} of={r.uploads} pct={r.same_file_rate_pct} />{" "}
                <span className="muted small">by {r.same_file_uploaders} user(s)</span>
              </dd>
            </div>
            <div>
              <dt>Questions asked again by the same user</dt>
              <dd>
                {r.repeated_questions} <span className="muted small">by {r.repeated_question_users} user(s)</span>
              </dd>
            </div>
            <div>
              <dt>Requesters with several cases in one category</dt>
              <dd>
                {r.requesters_with_several_cases_same_category}{" "}
                <span className="muted small">({r.cases_from_those_requesters} cases)</span>
              </dd>
            </div>
            <div>
              <dt>Claims with more than one case</dt>
              <dd>{r.claims_with_several_cases}</dd>
            </div>
          </dl>
        </section>
      </div>
      <section className="card section" aria-label="Denial notices">
        <h3>Denial notices (period)</h3>
        <p className="muted small">Counts only. No notice, name or number of a member is shown here.</p>
        <dl className="facts">
          <div>
            <dt>Notices added</dt>
            <dd>{n.notices}</dd>
          </div>
          <div>
            <dt>Reading</dt>
            <dd>
              {n.reading.read_as_denial} read as a denial, {n.reading.type_uncertain} of uncertain type, {n.reading.not_a_denial} not a denial notice,{" "}
              {n.reading.failed} failed, {n.reading.not_finished} not finished
            </dd>
          </div>
          <div>
            <dt>Details confirmed by the requester</dt>
            <dd>{n.confirmed_by_requester}</dd>
          </div>
          <div>
            <dt>Notices explained</dt>
            <dd>
              {n.explained}{" "}
              <span className="muted small">
                (English {n.explained_by_language.en ?? 0}, Telugu {n.explained_by_language.te ?? 0}, Hindi {n.explained_by_language.hi ?? 0})
              </span>
            </dd>
          </div>
          <div>
            <dt>Sent to a support person</dt>
            <dd>{n.sent_to_a_person}</dd>
          </div>
        </dl>
      </section>
      <section className="card section" aria-label="Limitations">
        <h3>Read these numbers with care</h3>
        <ul className="small">
          {o.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </section>
    </>
  );
}

export function SupportOperationsPanel({ range }: { range: { from: string; to: string } }) {
  const req = useRequest((signal) => adminService.supportOperations(range, signal));
  useEffect(() => {
    void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload on range change
  }, [range]);
  if (req.state.status === "error") return <ErrorState error={req.state.error} onRetry={() => void req.run()} />;
  if (req.state.status !== "success") return <LoadingState label="Loading support operations…" />;
  const o = req.state.data;
  return (
    <>
      <p className="muted small" role="status">
        {o.period.from} to {o.period.to} (UTC) · calculated {formatDateTime(o.generated_at)} when this page loaded
        (not live)
      </p>
      <Report o={o} />
    </>
  );
}
