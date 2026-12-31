// The signed-in user's password and two-step sign-in, and what an administrator can do for someone else.
import { apiRequest } from "../lib/api-client";
import { isLogin, isManagedUser, isTemporaryPassword, isTwoStepEnabled, isTwoStepSetup } from "../lib/validators";
import type { LoginResponse, ManagedUser, TemporaryPassword, TwoStepEnabled, TwoStepSetup, UserAccessAction } from "../types/api";

const user = (id: string) => `/admin/users/${encodeURIComponent(id)}`;

export const accountService = {
  changePassword: (current_password: string, new_password: string) =>
    apiRequest<LoginResponse>("/auth/password", { method: "POST", body: { current_password, new_password }, validate: isLogin }),
  askForHelp: (email: string) => apiRequest<null>("/auth/password-help", { method: "POST", body: { email }, auth: false, expectEmpty: true }),
  startTwoStep: (password: string) => apiRequest<TwoStepSetup>("/auth/two-step/setup", { method: "POST", body: { password }, validate: isTwoStepSetup }),
  confirmTwoStep: (code: string) => apiRequest<TwoStepEnabled>("/auth/two-step/confirm", { method: "POST", body: { code }, validate: isTwoStepEnabled }),
  stopTwoStep: (password: string, code: string) =>
    apiRequest<LoginResponse>("/auth/two-step/stop", { method: "POST", body: { password, code }, validate: isLogin }),
  changeAccess: (id: string, action: UserAccessAction) =>
    apiRequest<ManagedUser>(`${user(id)}/access`, { method: "POST", body: { action }, validate: isManagedUser }),
  resetPassword: (id: string) => apiRequest<TemporaryPassword>(`${user(id)}/password-reset`, { method: "POST", validate: isTemporaryPassword }),
};
