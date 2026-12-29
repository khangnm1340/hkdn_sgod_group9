import { createBrowserRouter } from 'react-router-dom';
import { AuthLayout } from '../layouts/AuthLayout';
import { EditorLayout } from '../layouts/EditorLayout';
import { MainLayout } from '../layouts/MainLayout';
import { PublicLayout } from '../layouts/PublicLayout';
import { CreateAccountPage } from '../pages/auth/CreateAccountPage';
import { LoginPage } from '../pages/auth/LoginPage';
import { ProfileSettingsPage } from '../pages/auth/ProfileSettingsPage';
import { AnnotatorEditorPage } from '../pages/editor/AnnotatorEditorPage';
import { JobsManagementPage } from '../pages/jobs/JobsManagementPage';
import { ModelsPage } from '../pages/models/ModelsPage';
import { NotFoundPage } from '../pages/NotFoundPage';
import { CreateOrganizationPage } from '../pages/organization/CreateOrganizationPage';
import { InvitationsPage } from '../pages/organization/InvitationsPage';
import { OrganizationPage } from '../pages/organization/OrganizationPage';
import { OverviewPage } from '../pages/overview/OverviewPage';
import { RequestsPage } from '../pages/requests/RequestsPage';
import { TaskDashboardPage } from '../pages/tasks/TaskDashboardPage';
import { TasksPage } from '../pages/tasks/TasksPage';
import { ProtectedRoute, PublicOnlyRoute } from './guards';

export const router = createBrowserRouter([
  // 1. Public landing page
  {
    element: <PublicLayout />,
    children: [{ path: '/', element: <OverviewPage /> }],
  },

  // 2. Auth pages
  {
    element: <PublicOnlyRoute />,
    children: [
      {
        element: <AuthLayout />,
        children: [
          { path: '/login', element: <LoginPage /> },
          { path: '/register', element: <CreateAccountPage /> },
        ],
      },
    ],
  },

  // 3. Main workspace & Editor pages
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <MainLayout />,
        children: [
          { path: '/organization', element: <OrganizationPage /> },
          { path: '/organizations/create', element: <CreateOrganizationPage /> },
          { path: '/invitations', element: <InvitationsPage /> },
          { path: '/tasks', element: <TasksPage /> },
          { path: '/tasks/:taskId/dashboard', element: <TaskDashboardPage /> },
          { path: '/jobs', element: <JobsManagementPage /> },
          { path: '/tasks/:taskId/jobs', element: <JobsManagementPage /> },
          { path: '/models', element: <ModelsPage /> },
          { path: '/requests', element: <RequestsPage /> },
          { path: '/profile', element: <ProfileSettingsPage /> },
        ],
      },
      {
        element: <EditorLayout />,
        children: [
          {
            path: '/tasks/:taskId/jobs/:jobId',
            element: <AnnotatorEditorPage />,
          },
          {
            path: '/tasks/:taskId/jobs/:jobId/images/:imageId/annotate',
            element: <AnnotatorEditorPage />,
          },
        ],
      },
    ],
  },

  // 4. Fallback 404
  { path: '*', element: <NotFoundPage /> },
]);
