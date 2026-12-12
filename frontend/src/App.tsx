import type { ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';

import { AuthProvider, useAuth } from '@/contexts/AuthContext';
import { DashboardLayout } from '@/layouts/DashboardLayout';
import { AuditLogsPage } from '@/pages/AuditLogsPage';
import { LoginPage } from '@/pages/LoginPage';
import { OverviewPage } from '@/pages/OverviewPage';
import { PermissionTestingPage } from '@/pages/PermissionTestingPage';
import { ProfilePage } from '@/pages/ProfilePage';
import { PublicConsentPage } from '@/pages/PublicConsentPage';
import { RegisterPage } from '@/pages/RegisterPage';
import { SecurityEventsPage } from '@/pages/SecurityEventsPage';
import { SessionsPage } from '@/pages/SessionsPage';
import { UsersPage } from '@/pages/UsersPage';
import { APP_ROUTES } from '@/routes';

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isInitializing } = useAuth();
  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#050811] text-xs font-mono text-cyan-400">
        Verifying session...
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to={APP_ROUTES.LOGIN} replace />;
  }
  return <>{children}</>;
}

function AdminRoute({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth();
  if (!isAdmin) {
    return <Navigate to={APP_ROUTES.DASHBOARD} replace />;
  }
  return <>{children}</>;
}

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path={APP_ROUTES.ROOT} element={<PublicConsentPage />} />
          <Route path={APP_ROUTES.CONSENT} element={<PublicConsentPage />} />
          <Route path={APP_ROUTES.LOGIN} element={<LoginPage />} />
          <Route path={APP_ROUTES.REGISTER} element={<RegisterPage />} />
          <Route
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            <Route path={APP_ROUTES.DASHBOARD} element={<OverviewPage />} />
            <Route path={APP_ROUTES.SESSIONS} element={<SessionsPage />} />
            <Route
              path={APP_ROUTES.PERMISSIONS}
              element={<PermissionTestingPage />}
            />
            <Route path={APP_ROUTES.AUDIT} element={<AuditLogsPage />} />
            <Route
              path={APP_ROUTES.SECURITY}
              element={
                <AdminRoute>
                  <SecurityEventsPage />
                </AdminRoute>
              }
            />
            <Route
              path={APP_ROUTES.USERS}
              element={
                <AdminRoute>
                  <UsersPage />
                </AdminRoute>
              }
            />
            <Route path={APP_ROUTES.PROFILE} element={<ProfilePage />} />
          </Route>
          <Route path="*" element={<Navigate to={APP_ROUTES.ROOT} replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
