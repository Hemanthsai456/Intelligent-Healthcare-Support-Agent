// Every notice the signed-in person added, a page at a time. The backend returns only their own.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Button, EmptyState, LoadingState, PageHeader } from "../components/ui";
import { DENIAL_TEXT } from "../features/denials/denial-i18n";
import { useDenialLanguage } from "../features/denials/denial-language";
import { NoticeTable } from "../features/denials/NoticeTable";
import { DenialError, DenialLanguage, TranslationNote } from "../features/denials/parts";
import { useRequest } from "../hooks/useRequest";
import { useUploadOptions } from "../hooks/useUploadOptions";
import { denialsService } from "../services";
import type { DenialSummary } from "../types/api";

const PAGE = 10;

export function DenialHistoryPage() {
  const lang = useDenialLanguage();
  const t = DENIAL_TEXT[lang];
  const navigate = useNavigate();
  const options = useUploadOptions();
  const [items, setItems] = useState<DenialSummary[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const req = useRequest((signal, cursor: string | null) => denialsService.list({ limit: PAGE, cursor }, signal));
  const load = (cursor: string | null) =>
    void req.run(cursor).then((page) => {
      if (!page) return;
      setItems((old) => (cursor ? [...(old ?? []), ...page.items] : page.items));
      setNext(page.next_cursor);
    });
  useEffect(() => {
    load(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- first page once
  }, []);
  const loading = req.state.status === "loading";
  return (
    <div lang={lang}>
      <PageHeader title={t.historyTitle} description={t.historyText} actions={<DenialLanguage />} />
      <TranslationNote />
      <p><Link to="/denials">← {t.back}</Link></p>
      {items && items.length > 0 && <NoticeTable items={items} lang={lang} full onOpen={(id) => navigate(`/denials?notice=${id}`)} />}
      {items?.length === 0 && <EmptyState title={t.emptyTitle}>{options && t.empty(options.retention_days)}</EmptyState>}
      {loading && !items && <LoadingState label={t.loadingList} />}
      {req.state.status === "error" && <DenialError error={req.state.error} lang={lang} onRetry={() => load(items ? next : null)} />}
      {items && next && <Button variant="secondary" busy={loading} onClick={() => load(next)}>{t.loadMore}</Button>}
    </div>
  );
}
