// IHSA 2.0 Phase 6 UI: the operations view and upload-scanning messages.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, describeError } from "../lib/errors";
import { apiError, authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

afterEach(() => {
  vi.unstubAllGlobals();
});

const REPORT = {
  generated_at: "2026-12-17T10:00:00Z",
  job_runner: "worker",
  malware_scanner: "eicar-test",
  queue: {
    counts: { QUEUED: 2, RUNNING: 1, SUCCEEDED: 40, DEAD: 1 },
    retrying: 1,
    oldest_queued_seconds: 95,
    dead_jobs: [{ job_id: "0f6a1c2e-0000-4000-8000-000000000001", kind: "document_analysis", attempts: 3, error_code: "STORAGE_UNAVAILABLE", finished_at: "2026-12-17T09:50:00Z" }],
  },
  workers: [{ worker_id: "host:42", mode: "worker", last_seen_at: "2026-12-17T10:00:00Z", seconds_since_seen: 3, jobs_succeeded: 40, jobs_failed: 2 }],
  documents: {
    scan_status: { CLEAN: 10, NOT_SCANNED: 4, QUARANTINED: 1 },
    analysis_jobs_24h: { COMPLETED: 9, FAILED: 1 },
    analysis_seconds_p50: 0.4,
    analysis_seconds_p95: 2.1,
    ocr_pages_24h: 3,
    quarantined: [],
  },
  assistant: {
    answers_24h: 20, by_evidence_status: { SUPPORTED: 15, INSUFFICIENT: 5 }, insufficient_or_conflicting_24h: 5,
    insufficient_or_conflicting_rate: 0.25, escalations_24h: 3, latency_ms_p50: 1400, latency_ms_p95: 2900,
    tool_results_24h: { SUCCEEDED: 12 }, tool_failures_24h: 0,
  },
  http: [{ route: "/chat/messages", requests: 20, mean_ms: 1500.2, p95_ms_upper_bound: 5000 }],
  audit_chain: { ok: false, events_checked: 812, first_position: 1, last_position: 812, head_hash: "85c951b8aa11223344556677", starts_after_purge: false, problems: ["Event 400 was edited after it was written."] },
  alerts: [
    { kind: "AUDIT_CHAIN_BROKEN", severity: "critical", message: "The audit chain check found 1 problem(s)." },
    { kind: "DEAD_LETTER_JOBS", severity: "high", message: "1 background job(s) failed every attempt." },
  ],
};

describe("operations", () => {
  it("shows queue state, alerts and a broken audit chain to an administrator", async () => {
    mockApi({
      ...authRoutes("ADMIN"),
      "GET /admin/operations": () => json(200, REPORT),
    });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("link", { name: "Operations" }));

    expect(await screen.findByText("Hash chain broken")).toBeInTheDocument();
    expect(screen.getByText("Event 400 was edited after it was written.")).toBeInTheDocument();
    expect(screen.getByText("Audit chain broken")).toBeInTheDocument();
    expect(screen.getByText("Dead-letter jobs", { selector: "h2" })).toBeInTheDocument();
    expect(screen.getByText("Storage unavailable")).toBeInTheDocument();
    expect(screen.getByText(/oldest waited 2 min/)).toBeInTheDocument();
    expect(screen.getByText("Demo scanner")).toBeInTheDocument();
    expect(screen.getByText("25% of answers")).toBeInTheDocument();
  });

  it("shows an error rather than zeros when the report fails", async () => {
    mockApi({
      ...authRoutes("ADMIN"),
      "GET /admin/operations": () => apiError(500, "INTERNAL_ERROR"),
    });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("link", { name: "Operations" }));
    expect(await screen.findByText("Something went wrong")).toBeInTheDocument();
    expect(screen.queryByText("Jobs waiting")).not.toBeInTheDocument();
  });
});

describe("upload scanning errors", () => {
  it.each([
    ["FILE_QUARANTINED", 422, "File held in quarantine"],
    ["DOCUMENT_QUARANTINED", 409, "Document is quarantined"],
    ["SCAN_UNAVAILABLE", 503, "Upload scanning is unavailable"],
  ])("%s has its own explanation", (code, status, title) => {
    expect(describeError(new ApiError({ kind: "http", status, code, message: "x" })).title).toBe(title);
  });
});
