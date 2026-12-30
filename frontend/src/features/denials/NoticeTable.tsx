// The person's notices: a short list on Denial help, every column and action on the history page.
import { Link } from "react-router-dom";

import { MetaBadge } from "../../components/status";
import { formatDate, formatDateTime } from "../../lib/format";
import type { DenialSummary, Language } from "../../types/api";
import { ANSWER_LANGUAGES } from "../chat/chat-i18n";
import { DENIAL_TEXT } from "./denial-i18n";
import { noticeMeta } from "./denial-text";
import { EXPLANATION_TEXT, statusMeta } from "./explanation-i18n";

export function NoticeTable({ items, lang, full = false, selected, onOpen }: { items: DenialSummary[]; lang: Language; full?: boolean; selected?: string | null; onOpen: (id: string) => void }) {
  const t = DENIAL_TEXT[lang];
  const c = t.col;
  const review = (n: DenialSummary) =>
    n.support_case ? `${n.support_case.case_number} (${t.caseState[n.support_case.status]})` : n.explanation_state ? EXPLANATION_TEXT[lang].review[n.explanation_state.human_review] : "—";
  const heads = full ? [c.notice, c.type, c.noticeDate, c.uploaded, c.status, c.explanation, c.language, c.review, c.updated, c.actions] : [c.notice, c.type, c.noticeDate, c.status];
  return (
    <div className="table-wrap">
      <table className={full ? "notice-history" : undefined}>
        <thead>
          <tr>{heads.map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {items.map((n) => {
            const e = n.explanation_state;
            const to = `/denials?notice=${n.denial_id}`;
            const link = (label: string, href: string) => <Link to={href} aria-label={`${label}: ${n.original_filename}`}>{label}</Link>;
            return (
              <tr key={n.denial_id} aria-current={n.denial_id === selected ? "true" : undefined}>
                <td data-label={c.notice}>
                  <button type="button" className="link-button" onClick={() => onOpen(n.denial_id)}>{n.original_filename}</button>
                  {n.reference_number && <div className="mono small">{n.reference_number}</div>}
                </td>
                <td data-label={c.type}>{n.notice_type ? t.type[n.notice_type] : "—"}</td>
                <td data-label={c.noticeDate}>{n.notice_date ? formatDate(n.notice_date) : "—"}</td>
                {full && <td data-label={c.uploaded}>{formatDate(n.created_at)}</td>}
                <td data-label={c.status}><MetaBadge meta={noticeMeta(n, lang)} /></td>
                {full && (
                  <>
                    <td data-label={c.explanation}>{e ? statusMeta(e.status, lang).label : t.notExplained}</td>
                    <td data-label={c.language}>{e ? ANSWER_LANGUAGES.filter((l) => e.languages.includes(l.code)).map((l) => <div key={l.code} lang={l.code}>{l.name}</div>) : "—"}</td>
                    <td data-label={c.review}>{review(n)}</td>
                    <td data-label={c.updated}>{formatDateTime(n.last_activity_at)}</td>
                    <td data-label={c.actions}>
                      <div className="notice-actions">
                        {e && link(t.openExplanation, `${to}&view=explanation`)}
                        {e && link(t.openQuestions, `${to}&view=explanation&part=questions`)}
                        {e && link(t.openSources, `${to}&view=explanation&part=sources`)}
                        {n.support_case && link(t.openCase, `/cases?case=${n.support_case.case_id}`)}
                        {!e && !n.support_case && "—"}
                      </div>
                    </td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
