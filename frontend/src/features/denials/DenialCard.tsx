// The way in to the denial pages, on the assistant's first screen and in the provider workspace.
import { useEffect, useId } from "react";
import { Link, useNavigate } from "react-router-dom";

import { MetaBadge } from "../../components/status";
import { useRequest } from "../../hooks/useRequest";
import { denialsService } from "../../services";
import type { Language } from "../../types/api";
import { QuickActionIcon } from "../chat/QuickActionIcon";
import { DENIAL_TEXT } from "./denial-i18n";
import { setDenialLanguage } from "./denial-language";
import { noticeMeta } from "./denial-text";

export function DenialCard({ lang }: { lang: Language }) {
  const t = DENIAL_TEXT[lang];
  const id = useId();
  const navigate = useNavigate();
  // The latest notice is an extra: when it can't be loaded, the card works without it.
  const latest = useRequest((signal) => denialsService.list({ limit: 1 }, signal));
  useEffect(() => {
    void latest.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);
  const notice = latest.state.status === "success" ? latest.state.data.items[0] : undefined;
  // Someone who uses another language here gets the denial pages in it too.
  const keepLanguage = () => lang !== "en" && setDenialLanguage(lang);
  return (
    <section className="denial-card" aria-label={t.cardTitle} lang={lang}>
      <button type="button" className="denial-card-main" aria-labelledby={`${id}-title`} aria-describedby={`${id}-text`} onClick={() => { keepLanguage(); navigate("/denials"); }}>
        <span className="denial-card-icon"><QuickActionIcon id="denial" /></span>
        <span className="denial-card-words">
          <strong id={`${id}-title`}>{t.cardTitle}</strong>
          <span id={`${id}-text`} className="small">{t.cardText}</span>
        </span>
        <span className="btn btn-primary" aria-hidden="true">{t.cardStart}</span>
      </button>
      {notice && (
        <p className="denial-card-latest small">
          <span className="muted">{t.cardLatest}:</span> <Link to={`/denials?notice=${notice.denial_id}`} onClick={keepLanguage}>{notice.original_filename}</Link> <MetaBadge meta={noticeMeta(notice, lang)} />
        </p>
      )}
    </section>
  );
}
