import { useEffect } from "react";

import { config } from "../lib/config";
import { documentsService } from "../services";
import type { UploadOptions } from "../types/api";
import { useRequest } from "./useRequest";

export type UploadLimits = Pick<UploadOptions, "accepted_types" | "max_bytes">;

/** The backend's usual values, used until its own answer arrives. The backend checks every upload itself. */
export const DEFAULT_LIMITS: UploadLimits = {
  accepted_types: Object.entries(config.acceptedUploadTypes).map(([mime_type, extensions]) => ({ mime_type, extensions })),
  max_bytes: config.maxUploadBytes,
};

/** What this server accepts, or null while it isn't known. */
export function useUploadOptions(): UploadOptions | null {
  const req = useRequest((signal) => documentsService.uploadOptions(signal));
  useEffect(() => {
    void req.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);
  return req.state.status === "success" ? req.state.data : null;
}
