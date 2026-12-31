// One list-and-detail screen for claims and prior authorizations, on both staff sides.
import { useEffect, useState, type ReactNode } from "react";

import { MetaBadge } from "../../components/status";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/ui";
import { useOpenParam } from "../../hooks/useOpenParam";
import { CLAIM_POLL_MS, usePolling } from "../../hooks/usePolling";
import { useRequest } from "../../hooks/useRequest";

type Meta = Parameters<typeof MetaBadge>[0]["meta"];

export interface DeskSource<Row, Full extends Row> {
  title: string;
  /** "claim" or "request", used in the short texts. */
  noun: string;
  filters: { value: string; label: string; statuses: string[] }[];
  list: (statuses: string[], signal: AbortSignal) => Promise<{ items: Row[]; has_more: boolean }>;
  get: (number: string, signal: AbortSignal) => Promise<Full>;
  number: (row: Row) => string;
  version: (row: Row) => number;
  meta: (row: Row) => Meta;
  line: (row: Row) => string;
}

/** Shows the record. `updated` is true right after this person saved a change to it. */
type RenderDetail<Full> = (record: Full, updated: boolean, onChanged: (record: Full) => void) => ReactNode;

export function DeskPage<Row, Full extends Row>({ source, opened, emptyHint, children }: {
  source: DeskSource<Row, Full>;
  /** A record to show straight away, such as one just submitted. */
  opened?: Full | null;
  emptyHint: string;
  children: RenderDetail<Full>;
}) {
  const { noun, filters } = source;
  const [filter, setFilter] = useState(filters[0]!.value);
  const [selected, setSelected] = useState<string | null>(null);
  const [savedVersion, setSavedVersion] = useState<number | null>(null);
  const list = useRequest((signal, value: string) => source.list(filters.find((f) => f.value === value)?.statuses ?? [], signal));
  const detail = useRequest((signal, number: string) => source.get(number, signal));

  const open = (number: string) => {
    setSelected(number);
    setSavedVersion(null);
    void detail.run(number);
  };
  const changed = (record: Full) => {
    setSavedVersion(source.version(record));
    void detail.refresh(source.number(record));
    void list.refresh(filter);
  };

  useEffect(() => {
    void list.run(filter);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload when the filter changes
  }, [filter]);
  useEffect(() => {
    if (!opened) return;
    open(source.number(opened));
    void list.refresh(filter);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when a new record arrives
  }, [opened]);
  useOpenParam((number) => {
    open(number);
    void list.refresh(filter);
  });
  usePolling(() => {
    if (list.state.status === "success") void list.refresh(filter);
    if (selected && detail.state.status === "success") void detail.refresh(selected);
  }, CLAIM_POLL_MS);

  const page = list.state.status === "success" ? list.state.data : null;
  return (
    <div className="two-col">
      <section aria-labelledby="desk-list" className="section">
        <div className="section-head">
          <h2 id="desk-list">{source.title}</h2>
          <div className="field field-inline">
            <label htmlFor="desk-filter">Show</label>
            <select id="desk-filter" value={filter} onChange={(e) => setFilter(e.target.value)}>
              {filters.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
            </select>
          </div>
        </div>
        {list.state.status === "loading" && <LoadingState label={`Loading ${noun}s…`} />}
        {list.state.status === "error" && <ErrorState error={list.state.error} onRetry={() => void list.run(filter)} />}
        {page?.items.length === 0 && <EmptyState title={`No ${noun}s to show`}>{emptyHint}</EmptyState>}
        {page && page.items.length > 0 && (
          <ul className="claim-list">
            {page.items.map((row) => {
              const number = source.number(row);
              return (
                <li key={number}>
                  <button type="button" className="claim-row" aria-pressed={selected === number} onClick={() => open(number)}>
                    <span className="mono">{number}</span>
                    <MetaBadge meta={source.meta(row)} />
                    <span className="muted small">{source.line(row)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        {page?.has_more && <Alert tone="info">Only the first 100 {noun}s are shown. Use the filter to narrow the list.</Alert>}
      </section>
      <div>
        {!selected && <EmptyState title={`Choose a ${noun}`}>Its details and next steps appear here.</EmptyState>}
        {detail.state.status === "loading" && <LoadingState label={`Loading ${noun}…`} />}
        {detail.state.status === "error" && selected && <ErrorState error={detail.state.error} onRetry={() => open(selected)} />}
        {detail.state.status === "success" &&
          children(detail.state.data, savedVersion === source.version(detail.state.data), changed)}
      </div>
    </div>
  );
}
