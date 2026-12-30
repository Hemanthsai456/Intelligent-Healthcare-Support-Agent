import type { Language } from "../../types/api";
import { DENIAL_TEXT } from "./denial-i18n";

/** The step being worked on. Only the upload has a real percentage, so only the upload shows one. */
export function Stages({ current, sent, note, lang }: { current: number; sent?: number; note?: string; lang: Language }) {
  const t = DENIAL_TEXT[lang];
  return (
    <div role="status" aria-label={t.progress}>
      <ol className="denial-stages">
        {t.stages.map((label, i) => (
          <li key={label} className={i < current ? "done" : i === current ? "active" : ""} aria-current={i === current ? "step" : undefined}>
            <span aria-hidden="true">{i < current ? "✔" : i === current ? "◐" : "○"}</span> <span>{label}</span>
            {i < current && <span className="sr-only"> ({t.done})</span>}
            {i === 0 && current === 0 && sent !== undefined && <span className="muted"> · {t.sent(sent)}</span>}
          </li>
        ))}
      </ol>
      {note && <p className="muted small">{note}</p>}
    </div>
  );
}
