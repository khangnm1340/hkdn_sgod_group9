import { Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { hasSession } from './api/client'
import Layout from './components/Layout'
import { AuthLayout } from './layouts/AuthLayout'
import { CreateAccountPage } from './pages/auth/CreateAccountPage'
import { ForgotPasswordPage } from './pages/auth/ForgotPasswordPage'
import { LoginPage } from './pages/auth/LoginPage'
import { ProfileSettingsPage } from './pages/auth/ProfileSettingsPage'
import { ResetPasswordPage } from './pages/auth/ResetPasswordPage'
import JobViewPage from './pages/JobViewPage'
import JobsPage from './pages/JobsPage'
import OverviewPage from './pages/OverviewPage'
import ProjectsPage from './pages/ProjectsPage'

/** Signed-in pages: without a session go to Sign In. */
function RequireAuth() {
  return hasSession() ? <Outlet /> : <Navigate to="/login" replace />
}

/** Sign In / Create Account / Forgot Password: already signed in -> Overview. */
function PublicOnly() {
  return hasSession() ? <Navigate to="/overview" replace /> : <Outlet />
}

export default function App() {
  return (
    <Routes>
      <Route element={<AuthLayout />}>
        <Route element={<PublicOnly />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<CreateAccountPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        </Route>
        {/* opened from the reset email, signed in or not */}
        <Route path="/reset-password" element={<ResetPasswordPage />} />
      </Route>
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route path="/overview" element={<OverviewPage />} />
          <Route path="/tasks" element={<ProjectsPage />} />
          <Route path="/projects" element={<Navigate to="/tasks" replace />} />
          <Route path="/profile" element={<ProfileSettingsPage />} />
          <Route path="/jobs" element={<JobsPage />} />
          <Route path="/jobs/:jobId" element={<JobViewPage />} />
        </Route>
      </Route>
      <Route path="/" element={<Navigate to="/overview" replace />} />
      <Route path="*" element={<Navigate to="/tasks" replace />} />
    </Routes>
  )
}
