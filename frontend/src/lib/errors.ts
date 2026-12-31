// Normalized API errors (backend format: doc 06 §4).

export type ApiErrorKind = "http" | "network" | "timeout" | "aborted" | "invalid_response";

export interface ApiErrorDetail {
  field?: string | null;
  issue: string;
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: ApiErrorDetail[];
  readonly retryAfterSeconds: number | null;

  constructor(init: {
    kind: ApiErrorKind;
    message: string;
    status?: number | null;
    code?: string;
    requestId?: string | null;
    details?: ApiErrorDetail[];
    retryAfterSeconds?: number | null;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.kind = init.kind;
    this.status = init.status ?? null;
    this.code = init.code ?? init.kind.toUpperCase();
    this.requestId = init.requestId ?? null;
    this.details = init.details ?? [];
    this.retryAfterSeconds = init.retryAfterSeconds ?? null;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

/** Human-readable explanation plus a next step. Never includes server internals. */
export function describeError(error: unknown): { title: string; message: string; retryable: boolean } {
  if (!isApiError(error)) {
    return { title: "Something went wrong", message: "An unexpected problem occurred. Please try again.", retryable: true };
  }
  switch (error.kind) {
    case "network":
      return {
        title: "Can't reach the IHSA service",
        message: "Check that the backend is running and your connection is working, then try again.",
        retryable: true,
      };
    case "timeout":
      return { title: "This is taking longer than expected", message: "The request timed out. Please try again.", retryable: true };
    case "invalid_response":
      return { title: "Unexpected response", message: "The service returned data this screen can't display.", retryable: true };
    case "aborted":
      return { title: "Request cancelled", message: "The request was cancelled.", retryable: true };
  }
  // IHSA 2.0 Phase 6: upload scanning outcomes need their own words, not the generic status text.
  switch (error.code) {
    case "FILE_QUARANTINED":
      return {
        title: "File held in quarantine",
        message: "The upload scanner flagged this file, so it was set aside and can't be analyzed. Upload a different file.",
        retryable: false,
      };
    case "DOCUMENT_QUARANTINED":
      return { title: "Document is quarantined", message: "The upload scanner flagged this file, so it can't be opened or analyzed.", retryable: false };
    case "UNSUPPORTED_FILE_TYPE":
      return { title: "File type not supported", message: "Only PDF, PNG and JPEG files can be used, and the content must match the file's name.", retryable: false };
    case "MALFORMED_FILE":
      return { title: "This file can't be opened", message: "It is empty, damaged or password protected. Save it again or upload another copy.", retryable: false };
    case "FILE_TOO_LARGE":
      return { title: "This file is too large", message: "Upload a smaller file, for example at a lower scan resolution.", retryable: false };
    case "DOCUMENT_IN_USE":
      return { title: "This document is in use", message: "It is linked to a support case or a checklist, so it can't be removed now.", retryable: false };
    case "DENIAL_NOT_READY":
      return { title: "These details changed", message: "The document was read again or isn't ready yet. Reload the page and check the latest details.", retryable: false };
    case "WRONG_PASSWORD":
      return { title: "The current password isn't right", message: "Nothing was changed. Type it again.", retryable: false };
    case "PASSWORD_NOT_ALLOWED":
      return { title: "Choose another password", message: "It must be new, and can't contain your name or email.", retryable: false };
    case "WRONG_CODE":
      return { title: "That code isn't right", message: "Wait for the next code in the app and type it. Each code works once.", retryable: false };
    case "TWO_STEP_STATE":
    case "NO_CHANGE":
      return { title: "This was already changed", message: "Reload the page to see how it is now.", retryable: false };
    case "ADMINISTRATOR_ACCOUNT":
      return { title: "Administrator accounts can't be changed here", message: "This protects the service from being locked by one stolen account.", retryable: false };
    case "SCAN_UNAVAILABLE":
      return {
        title: "Upload scanning is unavailable",
        message: "Uploads must be scanned before they're stored, and the scanner can't be reached. Nothing was saved. Try again shortly.",
        retryable: true,
      };
  }
  switch (error.status) {
    case 401:
      return { title: "Please sign in again", message: "Your session has ended.", retryable: false };
    case 403:
      return { title: "Not permitted", message: "Your account doesn't have permission to do this.", retryable: false };
    case 404:
      return { title: "Not found", message: "We couldn't find that item.", retryable: false };
    case 409: // refused because of the current state; the server's message says why, in words meant for the user
      return { title: "This can't be done now", message: error.message, retryable: false };
    case 422:
      return { title: "Check your input", message: error.details[0]?.issue ? `Some of the information entered isn't valid: ${error.details[0].issue}.` : "Some of the information entered isn't valid.", retryable: false };
    case 429:
      return {
        title: "Too many requests",
        message: error.retryAfterSeconds
          ? `Please wait about ${Math.ceil(error.retryAfterSeconds / 60)} minute(s) and try again.`
          : "Please wait a moment and try again.",
        retryable: false,
      };
    case 503:
      return { title: "Service temporarily unavailable", message: "A required service is unavailable. Please try again shortly.", retryable: true };
    default:
      return { title: "Something went wrong", message: "The service hit an unexpected problem. Please try again.", retryable: true };
  }
}
