// The bell in the top bar: how many changes are unread, and a list that opens the record each one is about.
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { CLAIM_POLL_MS, usePolling } from "../../hooks/usePolling";
import { formatDateTime } from "../../lib/format";
import { notificationsService } from "../../services/notifications";
import type { NotificationItem, NotificationList } from "../../types/api";

export function NotificationBell() {
  const navigate = useNavigate();
  const [data, setData] = useState<NotificationList | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  // Only the newest answer counts: a slow, older one must not bring back what was just marked as read.
  const latest = useRef(0);

  const show = async (request: Promise<NotificationList>) => {
    const turn = ++latest.current;
    try {
      const result = await request;
      if (turn !== latest.current) return;
      setData(result);
      setFailed(false);
    } catch {
      if (turn === latest.current) setFailed(true);
    }
  };
  const load = () => void show(notificationsService.list());

  useEffect(() => {
    load();
    return () => {
      latest.current = -1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once; usePolling keeps it fresh
  }, []);
  usePolling(load, CLAIM_POLL_MS);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    const onPress = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onPress);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onPress);
    };
  }, [open]);

  const follow = (n: NotificationItem) => {
    setOpen(false);
    if (!n.read) void show(notificationsService.markRead(n.notification_id));
    navigate(n.link);
  };

  const unread = data?.unread_count ?? 0;
  return (
    <div className="bell" ref={box}>
      <button ref={button} type="button" className="bell-button" aria-expanded={open} aria-controls="notifications"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        onClick={() => {
          if (!open) load();
          setOpen(!open);
        }}>
        <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a2 2 0 0 0 3.4 0" />
        </svg>
        {unread > 0 && <span className="bell-count" aria-hidden="true">{unread > 99 ? "99+" : unread}</span>}
      </button>
      <span className="sr-only" role="status">{unread ? `${unread} unread notifications` : ""}</span>
      {open && (
        <section id="notifications" className="bell-panel" aria-labelledby="bell-title">
          <div className="bell-head">
            <h2 id="bell-title">Notifications</h2>
            {unread > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => void show(notificationsService.markAllRead())}>Mark all as read</button>
            )}
          </div>
          {failed && <p className="bell-note">Notifications can't be loaded right now. This keeps trying.</p>}
          {data?.items.length === 0 && <p className="bell-note">Nothing yet. You'll see a line here when something you work on changes.</p>}
          {data && data.items.length > 0 && (
            <ul>
              {data.items.map((n) => (
                <li key={n.notification_id}>
                  <button type="button" className={n.read ? "bell-item" : "bell-item unread"} onClick={() => follow(n)}>
                    <span>{!n.read && <span className="sr-only">Unread: </span>}{n.title}</span>
                    <time dateTime={n.created_at}>{formatDateTime(n.created_at)}</time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
