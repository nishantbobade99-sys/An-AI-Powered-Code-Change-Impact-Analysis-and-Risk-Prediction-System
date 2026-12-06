import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppLayout } from './layouts/AppLayout';
import { ProtectedRoute } from './components/layout/ProtectedRoute';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { DashboardPage } from './pages/DashboardPage';
import { NewAnalysisPage } from './pages/NewAnalysisPage';
import { ProjectOverviewPage } from './pages/ProjectOverviewPage';
import { DependencyExplorerPage } from './pages/DependencyExplorerPage';
import { ChangeImpactPage } from './pages/ChangeImpactPage';
import { AiInsightsPage } from './pages/AiInsightsPage';
import { HistoryReportsPage } from './pages/HistoryReportsPage';
import { ProfileSettingsPage } from './pages/ProfileSettingsPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          <Route element={<ProtectedRoute />}>
            <Route element={<AppLayout />}>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/analyze" element={<NewAnalysisPage />} />
              <Route path="/projects/:projectId" element={<ProjectOverviewPage />} />
              <Route path="/projects/:projectId/graph" element={<DependencyExplorerPage />} />
              <Route path="/projects/:projectId/impact" element={<ChangeImpactPage />} />
              <Route path="/projects/:projectId/ai" element={<AiInsightsPage />} />
              <Route path="/history" element={<HistoryReportsPage />} />
              <Route path="/settings" element={<ProfileSettingsPage />} />
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
