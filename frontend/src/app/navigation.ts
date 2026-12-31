// Role-aware navigation (doc 08 §3), driven by the permission list from GET /auth/me.
// This controls what is shown, not what is allowed: the backend enforces every request.
import type { Role } from "../types/api";

export interface NavItem {
  path: string;
  label: string;
  /** User needs at least one of these permissions to see the item. */
  anyOf: string[];
  /** Roles excluded from seeing this item even if they have a matching permission. */
  excludeRoles?: Role[];
}

export const NAV_ITEMS: NavItem[] = [
  { path: "/provider", label: "Workspace", anyOf: ["readiness:create"] },
  { path: "/chat", label: "Assistant", anyOf: ["chat:use"], excludeRoles: ["ADMIN"] },
  { path: "/claims", label: "My claims", anyOf: ["claims:read:own"] },
  { path: "/my-authorizations", label: "Prior authorizations", anyOf: ["authorizations:read:own"] },
  { path: "/provider-authorizations", label: "Prior authorizations", anyOf: ["authorizations:request"] },
  { path: "/provider-claims", label: "Claims", anyOf: ["claims:submit"] },
  { path: "/claim-processing", label: "Claim processing", anyOf: ["claims:process"] },
  { path: "/authorization-reviews", label: "Prior authorizations", anyOf: ["authorizations:decide"] },
  { path: "/appeal-reviews", label: "Appeals", anyOf: ["appeals:decide"] },
  { path: "/benefits", label: "Plan benefits", anyOf: ["benefits:read:own", "benefits:read:any"] },
  { path: "/plan-documents", label: "Plan documents", anyOf: ["knowledge:read"] },
  { path: "/policy-changes", label: "Policy changes", anyOf: ["policy_changes:read"] },
  { path: "/documents", label: "Documents", anyOf: ["documents:upload"] },
  { path: "/denials", label: "Denial help", anyOf: ["documents:upload"] },
  { path: "/readiness", label: "PA readiness", anyOf: ["readiness:create"] },
  { path: "/cases", label: "Support cases", anyOf: ["cases:read:own"] },
  { path: "/agent", label: "Case queue", anyOf: ["cases:read:queue"] },
  { path: "/denial-reviews", label: "Denial reviews", anyOf: ["cases:read:queue", "cases:read:metadata_all"] },
  { path: "/document-reviews", label: "Document review", anyOf: ["documents:review:case_linked"] },
  { path: "/admin", label: "Admin dashboard", anyOf: ["metrics:read"] },
  { path: "/operations", label: "Operations", anyOf: ["metrics:read"] },
  { path: "/users", label: "Users", anyOf: ["users:manage"] },
];

export const HOME_BY_ROLE: Record<Role, string> = {
  MEMBER: "/chat",
  PROVIDER: "/provider",
  SUPPORT_AGENT: "/agent",
  CLAIMS_PROCESSOR: "/claim-processing",
  ADMIN: "/admin",
};

export function visibleNav(permissions: readonly string[], role?: Role): NavItem[] {
  return NAV_ITEMS.filter(
    (item) => item.anyOf.some((p) => permissions.includes(p)) && (!role || !item.excludeRoles?.includes(role))
  );
}
