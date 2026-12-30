import { useId, useRef, useState, type DragEvent } from "react";

import { DEFAULT_LIMITS, type UploadLimits } from "../hooks/useUploadOptions";
import { formatBytes } from "../lib/format";

export interface FileCheck {
  ok: boolean;
  problem?: "type" | "mismatch" | "empty" | "size";
  reason?: string;
}

export interface DropzoneText {
  drop: string;
  choose: string;
  hint: string;
  problem: Record<NonNullable<FileCheck["problem"]>, string>;
}

/** "PDF, PNG or JPEG", from the types the server accepts. */
export function typeNames(limits: UploadLimits, or = "or"): string {
  const names = limits.accepted_types.map((t) => t.mime_type.split("/").pop()!.toUpperCase());
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} ${or} ${names[names.length - 1]}` : names.join("");
}

const defaultText = (limits: UploadLimits): DropzoneText => ({
  drop: "Drop a file here or choose one",
  choose: "Choose file",
  hint: `${typeNames(limits)} · up to ${formatBytes(limits.max_bytes)} · synthetic sample documents only`,
  problem: {
    type: `Only ${typeNames(limits, "and")} files are supported.`,
    mismatch: "The file type doesn't match its extension.",
    empty: "This file is empty.",
    size: `Files must be ${formatBytes(limits.max_bytes)} or smaller.`,
  },
});

/** Usability checks only; the backend validates type, size and content independently. */
export function checkFile(file: File, limits: UploadLimits = DEFAULT_LIMITS, text = defaultText(limits)): FileCheck {
  const ext = file.name.includes(".") ? `.${file.name.split(".").pop()!.toLowerCase()}` : "";
  const refuse = (problem: NonNullable<FileCheck["problem"]>): FileCheck => ({ ok: false, problem, reason: text.problem[problem] });
  if (!limits.accepted_types.some((t) => t.extensions.includes(ext))) return refuse("type");
  if (file.type && !limits.accepted_types.some((t) => t.mime_type === file.type && t.extensions.includes(ext))) return refuse("mismatch");
  if (file.size === 0) return refuse("empty");
  if (file.size > limits.max_bytes) return refuse("size");
  return { ok: true };
}

export function FileDropzone({ onSelect, limits = DEFAULT_LIMITS, text = defaultText(limits) }: {
  onSelect: (file: File | null, check: FileCheck | null) => void;
  limits?: UploadLimits;
  text?: DropzoneText;
}) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const choose = (file: File | undefined) => (file ? onSelect(file, checkFile(file, limits, text)) : onSelect(null, null));

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    choose(e.dataTransfer.files[0]);
  };

  return (
    <div
      className={`dropzone ${dragging ? "dragging" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <p className="state-title">{text.drop}</p>
      <p className="muted small">{text.hint}</p>
      <label htmlFor={inputId} className="btn btn-secondary">
        {text.choose}
      </label>
      <input
        ref={inputRef}
        id={inputId}
        className="sr-only"
        type="file"
        accept={limits.accepted_types.flatMap((t) => [...t.extensions, t.mime_type]).join(",")}
        onChange={(e) => choose(e.target.files?.[0])}
      />
    </div>
  );
}
