import { Navigate, Route, Routes } from "react-router-dom";

import { AppLayout } from "../components/layout/AppLayout";
import { SessionProvider, useSession } from "../features/auth/session";
import { ChatProvider } from "../features/chat/chat-state";
import { BenefitsPage } from "../pages/BenefitsPage";
import { PlanDocumentsPage } from "../pages/PlanDocumentsPage";
import { PolicyChangesPage } from "../pages/PolicyChangesPage";
import { UsersPage } from "../pages/UsersPage";
import { ChatPage } from "../pages/ChatPage";
import { ClaimsPage } from "../pages/ClaimsPage";
import { ClaimProcessingPage } from "../pages/ClaimProcessingPage";
import { AppealReviewsPage } from "../pages/AppealReviewsPage";
import { AuthorizationReviewsPage } from "../pages/AuthorizationReviewsPage";
import { MyAuthorizationsPage } from "../pages/MyAuthorizationsPage";
import { ProviderAuthorizationsPage } from "../pages/ProviderAuthorizationsPage";
import { ProviderClaimsPage } from "../pages/ProviderClaimsPage";
import { DenialHistoryPage } from "../pages/DenialHistoryPage";
import { DenialsPage } from "../pages/DenialsPage";
import { DocumentsPage } from "../pages/DocumentsPage";
import { LoginPage } from "../pages/LoginPage";
import { CasesPage } from "../pages/CasesPage";
import { AdminPage } from "../pages/AdminPage";
import { OperationsPage } from "../pages/OperationsPage";
import { AgentPage } from "../pages/AgentPage";
import { ProviderWorkspacePage } from "../pages/PreparedPages";
import { ReadinessPage } from "../pages/ReadinessPage";
import { DenialReviewsPage } from "../pages/DenialReviewsPage";
import { AccountPage } from "../pages/AccountPage";
import { ReviewQueuePage } from "../pages/ReviewQueuePage";
import { NotFoundPage } from "../pages/StatusPages";
import { RequirePermission, RequireSession } from "./guards";
import { HOME_BY_ROLE, NAV_ITEMS } from "./navigation";

const anyOf = (path: string) => NAV_ITEMS.find((item) => item.path === path)?.anyOf ?? [];

function Home() {
  const { user } = useSession();
  return <Navigate to={user ? HOME_BY_ROLE[user.role] : "/login"} replace />;
}

export function AppRoutes() {
  const guarded = (path: string, element: JSX.Element) => (
    <Route path={path} element={<RequirePermission anyOf={anyOf(path)}>{element}</RequirePermission>} />
  );
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireSession>
            <AppLayout />
          </RequireSession>
        }
      >
        <Route index element={<Home />} />
        {guarded("/provider", <ProviderWorkspacePage />)}
        {guarded("/chat", <ChatPage />)}
        {guarded("/claims", <ClaimsPage />)}
        {guarded("/provider-claims", <ProviderClaimsPage />)}
        {guarded("/claim-processing", <ClaimProcessingPage />)}
        {guarded("/my-authorizations", <MyAuthorizationsPage />)}
        {guarded("/provider-authorizations", <ProviderAuthorizationsPage />)}
        {guarded("/authorization-reviews", <AuthorizationReviewsPage />)}
        {guarded("/appeal-reviews", <AppealReviewsPage />)}
        {guarded("/benefits", <BenefitsPage />)}
        {guarded("/plan-documents", <PlanDocumentsPage />)}
        {guarded("/policy-changes", <PolicyChangesPage />)}
        {guarded("/documents", <DocumentsPage />)}
        {guarded("/denials", <DenialsPage />)}
        <Route path="/denials/history" element={<RequirePermission anyOf={anyOf("/denials")}><DenialHistoryPage /></RequirePermission>} />
        {guarded("/readiness", <ReadinessPage />)}
        {guarded("/cases", <CasesPage />)}
        {guarded("/agent", <AgentPage />)}
        {guarded("/denial-reviews", <DenialReviewsPage />)}
        {guarded("/document-reviews", <ReviewQueuePage />)}
        {guarded("/admin", <AdminPage />)}
        {guarded("/operations", <OperationsPage />)}
        {guarded("/users", <UsersPage />)}
        <Route path="/account" element={<AccountPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <SessionProvider>
      <ChatProvider>
        <AppRoutes />
      </ChatProvider>
    </SessionProvider>
  );
}
