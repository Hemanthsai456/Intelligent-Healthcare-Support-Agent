// Dropping a file (Phase 7): the same checks as choosing one, and the way to choose stays open to the keyboard.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";

import { FileDropzone } from "./FileDropzone";

const zone = (container: HTMLElement) => container.querySelector<HTMLElement>(".dropzone")!;
const pdf = new File(["%PDF-1.7"], "notice.pdf", { type: "application/pdf" });

describe("FileDropzone", () => {
  it("takes a dropped file and shows where it can be dropped", () => {
    const chosen = vi.fn();
    const { container } = render(<FileDropzone onSelect={chosen} />);
    fireEvent.dragOver(zone(container));
    expect(zone(container)).toHaveClass("dragging");
    fireEvent.dragLeave(zone(container));
    expect(zone(container)).not.toHaveClass("dragging");
    fireEvent.dragOver(zone(container));
    fireEvent.drop(zone(container), { dataTransfer: { files: [pdf] } });
    expect(zone(container)).not.toHaveClass("dragging");
    expect(chosen).toHaveBeenCalledWith(pdf, { ok: true });
  });

  it.each([
    [new File(["MZ"], "notice.exe", { type: "application/x-msdownload" }), "type"],
    [new File(["%PDF"], "notice.pdf", { type: "image/png" }), "mismatch"],
    [new File([], "notice.pdf", { type: "application/pdf" }), "empty"],
  ])("checks a dropped file like a chosen one (%#)", (file, problem) => {
    const chosen = vi.fn();
    const { container } = render(<FileDropzone onSelect={chosen} />);
    fireEvent.drop(zone(container), { dataTransfer: { files: [file] } });
    expect(chosen.mock.calls[0]?.[1]).toMatchObject({ ok: false, problem });
  });

  it("takes only the first of several files, and nothing when text is dropped", () => {
    const chosen = vi.fn();
    const { container } = render(<FileDropzone onSelect={chosen} />);
    fireEvent.drop(zone(container), { dataTransfer: { files: [pdf, new File(["x"], "b.pdf")] } });
    fireEvent.drop(zone(container), { dataTransfer: { files: [] } });
    expect(chosen.mock.calls.map((c) => c[0])).toEqual([pdf, null]);
  });

  it("can be reached with the keyboard and has no accessibility violations", async () => {
    const { container } = render(<main><FileDropzone onSelect={vi.fn()} /></main>);
    await userEvent.tab();
    expect(screen.getByLabelText("Choose file")).toHaveFocus();
    const found = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(found.violations.map((v) => v.id)).toEqual([]);
  });
});
