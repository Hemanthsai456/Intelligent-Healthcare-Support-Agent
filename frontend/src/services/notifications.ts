// The signed-in user's own notifications.
import { apiRequest } from "../lib/api-client";
import { isNotificationList } from "../lib/validators";
import type { NotificationList } from "../types/api";

const read = (body: { notification_ids: string[] } | { all: true }) =>
  apiRequest<NotificationList>("/notifications/read", { method: "POST", body, validate: isNotificationList });

export const notificationsService = {
  list: (signal?: AbortSignal) => apiRequest<NotificationList>("/notifications", { signal, validate: isNotificationList }),
  markRead: (id: string) => read({ notification_ids: [id] }),
  markAllRead: () => read({ all: true }),
};
