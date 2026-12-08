import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './context/AuthContext';
import { LandingReviewPage } from './pages/LandingReviewPage';

const AuthPage = lazy(() => import('./pages/AuthPage'));
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const ProjectWorkspacePage = lazy(() =>
  import('./pages/ProjectWorkspacePage').then((m) => ({ default: m.ProjectWorkspacePage }))
);
const InviteAcceptPage = lazy(() => import('./pages/InviteAcceptPage'));
const CustomerPortalPage = lazy(() => import('./pages/CustomerPortalPage'));

const queryClient = new QueryClient();

function PageFallback() {
  return (
    <div className="min-h-screen bg-[#F8F7F2] flex items-center justify-center text-sm font-semibold text-[#646464]">
      Loading BriefReady...
    </div>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<PageFallback />}>
            <Routes>
              <Route path="/" element={<LandingReviewPage />} />
              <Route path="/auth" element={<AuthPage />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/projects/:id" element={<ProjectWorkspacePage />} />
              <Route path="/invite/:token" element={<InviteAcceptPage />} />
              <Route path="/portal/:id" element={<CustomerPortalPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
