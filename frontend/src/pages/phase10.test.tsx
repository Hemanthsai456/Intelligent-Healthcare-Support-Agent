// IHSA 2.0 Phase 10 UI: downloading a document through a short-lived signed link.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { apiError, json, mockApi } from "../test/fetch-mock";
import { DownloadButton } from "./DocumentsPage";

afterEach(() => vi.unstubAllGlobals());

describe("Download original", () => {
  it("asks for a short-lived link and opens it on the API host, not the storage bucket", async () => {
    const { calls } = mockApi({
      "POST /documents/d-1/download-link": () =>
        json(200, { document_id: "d-1", url: "/api/v1/documents/download/abc.def", expires_at: "2026-11-01T10:05:00Z", expires_in_seconds: 300 }),
    });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, href: "http://localhost:5173/documents", assign });
    const user = userEvent.setup();
    render(<DownloadButton documentId="d-1" />);
    await user.click(screen.getByRole("button", { name: "Download original" }));
    expect(await screen.findByText(/works for 5 minutes and only for you/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(assign).toHaveBeenCalledWith("http://api.test/api/v1/documents/download/abc.def");
  });

  it("shows the error when a link can't be made", async () => {
    mockApi({ "POST /documents/d-2/download-link": () => apiError(409, "DOCUMENT_QUARANTINED", "This file was blocked by the security scan.") });
    const user = userEvent.setup();
    render(<DownloadButton documentId="d-2" />);
    await user.click(screen.getByRole("button", { name: "Download original" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
