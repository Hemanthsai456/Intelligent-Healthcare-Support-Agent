// IHSA 2.0 Phase 6 operations view. Everything comes from GET /admin/operations: queue and worker state, upload
// scanning, assistant and request timings, the audit-chain check and active alerts. A failed request shows an
// error, never zeros; a value with no data shows "—".
import { useEffect } from "react";

import { Alert, Button, ErrorState, LoadingState, PageHeader, StatusBadge, type BadgeTone } from "../components/ui";
import { useRequest } from "../hooks/useRequest";
import { formatDateTime, humanize } from "../lib/format";
import { adminService } from "../services";
import type { OperationsAlert, OperationsReport } from "../types/api";

const dash = (v: number | null | undefined, unit = "") => (v === null || v === undefined ? "—" : `${v}${unit}`);

const SEVERITY: Record<OperationsAlert["severity"], { tone: BadgeTone; icon: string; label: string }> = {
  critical: { tone: "danger", icon: "✖", label: "Critical" },
  high: { tone: "danger", icon: "⚠", label: "High" },
  medium: { tone: "warning", icon: "⚠", label: "Medium" },
  info: { tone: "info", icon: "ℹ", label: "Info" },
};

function Stat({ label, value, help }: { label: string; value: string | number; help: string }) {
  return (
    <div className="stat card">
      <p className="stat-value">{value}</p>
      <p className="stat-label">{label}</p>
      <p className="muted small">{help}</p>
    </div>
  );
}

function ago(seconds: number | null) {
  if (seconds === null) return "—";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  return `${Math.round(seconds / 3600)} h`;
}

function Alerts({ alerts }: { alerts: OperationsAlert[] }) {
  return (
    <section className="card section" aria-label="Active alerts">
      <h2>Active alerts</h2>
      {alerts.length === 0 ? (
        <p className="muted">No active alerts.</p>
      ) : (
        <ul className="plain-list">
          {alerts.map((a, i) => (
            <li key={`${a.kind}-${a.subject ?? i}`}>
              <StatusBadge {...SEVERITY[a.severity]} /> <strong>{humanize(a.kind)}</strong> — {a.message}
              {a.subject && <span className="muted small"> (account {a.subject.slice(0, 8)}…)</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Report({ r }: { r: OperationsReport }) {
  const q = r.queue;
  const liveWorkers = r.workers.filter((w) => w.mode === "worker" && w.seconds_since_seen < 60);
  return (
    <>
      <Alerts alerts={r.alerts} />
      <div className="stats">
        <Stat label="Jobs waiting" value={q.counts.QUEUED} help={`${q.retrying} retrying; oldest waited ${ago(q.oldest_queued_seconds)}`} />
        <Stat label="Jobs running" value={q.counts.RUNNING} help={`Runner: ${r.job_runner === "worker" ? "separate worker" : "inside the API"}`} />
        <Stat label="Dead-letter jobs" value={q.counts.DEAD} help="Failed every attempt; the document shows the failure" />
        <Stat label="Workers reporting" value={liveWorkers.length} help={r.job_runner === "worker" ? "Seen in the last minute" : "Not needed in in-process mode"} />
        <Stat label="Quarantined uploads" value={r.documents.scan_status.QUARANTINED} help={`Scanner: ${r.malware_scanner}`} />
        <Stat label="Answers (24 h)" value={r.assistant.answers_24h} help={`${r.assistant.escalations_24h} offered a person`} />
        <Stat
          label="Couldn't answer from documents (24 h)"
          value={r.assistant.insufficient_or_conflicting_24h}
          help={r.assistant.insufficient_or_conflicting_rate === null ? "No answers yet" : `${Math.round(r.assistant.insufficient_or_conflicting_rate * 100)}% of answers`}
        />
        <Stat label="Tool failures (24 h)" value={r.assistant.tool_failures_24h} help="Tool calls that did not succeed" />
      </div>

      <div className="grid-2">
        <section className="card section" aria-label="Audit log integrity">
          <h2>Audit log integrity</h2>
          <p>
            {r.audit_chain.ok ? (
              <StatusBadge tone="success" icon="✔" label="Hash chain intact" />
            ) : (
              <StatusBadge tone="danger" icon="✖" label="Hash chain broken" />
            )}
          </p>
          <dl className="facts">
            <div>
              <dt>Events checked</dt>
              <dd>{r.audit_chain.events_checked}</dd>
            </div>
            <div>
              <dt>Positions</dt>
              <dd>
                {dash(r.audit_chain.first_position)} – {dash(r.audit_chain.last_position)}
                {r.audit_chain.starts_after_purge && <span className="muted small"> (older events removed by retention)</span>}
              </dd>
            </div>
            <div>
              <dt>Head hash</dt>
              <dd>
                <code>{r.audit_chain.head_hash ? `${r.audit_chain.head_hash.slice(0, 16)}…` : "—"}</code>
              </dd>
            </div>
          </dl>
          {r.audit_chain.problems.length > 0 && (
            <ul>
              {r.audit_chain.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          )}
          <p className="muted small">
            Each event stores a hash of itself and the previous event, so editing or deleting a row breaks the chain. Keep a copy of the head hash elsewhere to detect a full rewrite.
          </p>
        </section>

        <section className="card section" aria-label="Document processing">
          <h2>Document processing (24 h)</h2>
          <dl className="facts">
            <div>
              <dt>Analysis time p50 / p95</dt>
              <dd>
                {dash(r.documents.analysis_seconds_p50, " s")} / {dash(r.documents.analysis_seconds_p95, " s")}
              </dd>
            </div>
            <div>
              <dt>Jobs by status</dt>
              <dd>
                {Object.keys(r.documents.analysis_jobs_24h).length === 0
                  ? "None"
                  : Object.entries(r.documents.analysis_jobs_24h).map(([k, n]) => `${humanize(k)}: ${n}`).join(", ")}
              </dd>
            </div>
            <div>
              <dt>Pages read by OCR</dt>
              <dd>{r.documents.ocr_pages_24h}</dd>
            </div>
            <div>
              <dt>Stored uploads by scan result</dt>
              <dd>
                Clean {r.documents.scan_status.CLEAN} · Not scanned {r.documents.scan_status.NOT_SCANNED} · Quarantined {r.documents.scan_status.QUARANTINED}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      {q.dead_jobs.length > 0 && (
        <section className="card section" aria-label="Dead-letter jobs">
          <h2>Dead-letter jobs</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Job</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Attempts</th>
                  <th scope="col">Last error</th>
                  <th scope="col">Finished</th>
                </tr>
              </thead>
              <tbody>
                {q.dead_jobs.map((j) => (
                  <tr key={j.job_id}>
                    <td>
                      <code>{j.job_id.slice(0, 8)}</code>
                    </td>
                    <td>{humanize(j.kind)}</td>
                    <td className="num">{j.attempts}</td>
                    <td>{j.error_code ? humanize(j.error_code) : "—"}</td>
                    <td>{j.finished_at ? formatDateTime(j.finished_at) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="grid-2">
        <section className="card section" aria-label="Workers">
          <h2>Job runners</h2>
          {r.workers.length === 0 ? (
            <p className="muted">No runner has reported yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th scope="col">Runner</th>
                  <th scope="col">Last seen</th>
                  <th scope="col">Succeeded</th>
                  <th scope="col">Failed</th>
                </tr>
              </thead>
              <tbody>
                {r.workers.map((w) => (
                  <tr key={w.worker_id}>
                    <td>
                      <code>{w.worker_id}</code> <span className="muted small">{w.mode === "worker" ? "worker" : "API"}</span>
                    </td>
                    <td>{ago(w.seconds_since_seen)} ago</td>
                    <td className="num">{w.jobs_succeeded}</td>
                    <td className="num">{w.jobs_failed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="card section" aria-label="Request timings">
          <h2>Request timings</h2>
          <p className="muted small">This API process only, since it started. p95 is the upper edge of the matching timing bucket.</p>
          {r.http.length === 0 ? (
            <p className="muted">No requests recorded yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th scope="col">Route</th>
                  <th scope="col">Requests</th>
                  <th scope="col">Mean</th>
                  <th scope="col">p95 ≤</th>
                </tr>
              </thead>
              <tbody>
                {r.http.map((h) => (
                  <tr key={h.route}>
                    <td>
                      <code>{h.route}</code>
                    </td>
                    <td className="num">{h.requests}</td>
                    <td className="num">{dash(h.mean_ms, " ms")}</td>
                    <td className="num">{h.p95_ms_upper_bound === null ? "> 10 s" : `${h.p95_ms_upper_bound} ms`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted small">
            Assistant answer latency (24 h, all processes): p50 {dash(r.assistant.latency_ms_p50, " ms")} · p95 {dash(r.assistant.latency_ms_p95, " ms")}
          </p>
        </section>
      </div>
      <p className="muted small">Generated {formatDateTime(r.generated_at)}. Prometheus text format is available at /api/v1/metrics for the same role.</p>
    </>
  );
}

export function OperationsPage() {
  const report = useRequest((signal) => adminService.operations(signal));
  useEffect(() => {
    void report.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once on mount
  }, []);
  return (
    <>
      <PageHeader
        title="Operations"
        description="Background jobs, upload scanning, timings, audit-log integrity and security alerts."
        actions={
          <Button variant="secondary" onClick={() => void report.refresh()}>
            Refresh
          </Button>
        }
      />
      {report.state.status === "loading" && <LoadingState label="Loading operations report…" />}
      {report.state.status === "error" && <ErrorState error={report.state.error} onRetry={() => void report.run()} />}
      {report.state.status === "success" && (
        <>
          {report.state.data.malware_scanner === "eicar-test" && (
            <Alert tone="warning" title="Demo scanner">
              The eicar-test scanner only recognises the standard anti-virus test string. It is for demonstrations, not protection.
            </Alert>
          )}
          <Report r={report.state.data} />
        </>
      )}
    </>
  );
}
