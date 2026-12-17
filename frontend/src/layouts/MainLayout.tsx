import { useMutation } from '@tanstack/react-query';
import { User } from 'lucide-react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth-context';
import './MainLayout.css';

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();

  const logoutMutation = useMutation({
    mutationFn: logout,
    onSettled: () => navigate('/login', { replace: true }),
  });

  if (!user) return null;

  const fullName =
    [user.first_name, user.last_name].filter(Boolean).join(' ') || user.email;

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `main-nav__link${isActive ? ' main-nav__link--active' : ''}`;
  const isJobsRoute =
    location.pathname === '/jobs' || location.pathname.includes('/jobs');

  return (
    <div className="main-shell">
      <header className="main-header">
        <nav className="main-nav" aria-label="Main navigation">
          <div className="main-nav__left">
            <Link to="/" className="main-nav__brand">
              LABEL SPACE
            </Link>
            <span className="main-nav__divider" aria-hidden="true" />
            <div className="main-nav__links">
              <NavLink to="/" end className={navLinkClass}>
                Overview
              </NavLink>
              <NavLink to="/tasks" end className={navLinkClass}>
                Tasks
              </NavLink>
              <NavLink
                to="/jobs"
                className={`main-nav__link${isJobsRoute ? ' main-nav__link--active' : ''}`}
              >
                Jobs
              </NavLink>
              <NavLink to="/models" className={navLinkClass}>
                Models
              </NavLink>
              <NavLink to="/requests" className={navLinkClass}>
                Requests
              </NavLink>
              <NavLink to="/profile" className={navLinkClass}>
                Profile Setting
              </NavLink>
            </div>
          </div>

          <div className="main-nav__right">
            <Link to="/profile" className="main-nav__user">
              <User size={16} aria-hidden="true" />
              <span className="main-nav__user-info">
                <span className="main-nav__user-name">{fullName}</span>
                <span className="main-nav__user-email">{user.email}</span>
              </span>
            </Link>
            <button
              type="button"
              className="main-nav__logout"
              disabled={logoutMutation.isPending}
              onClick={() => logoutMutation.mutate()}
            >
              {logoutMutation.isPending ? 'Logging out...' : 'Logout'}
            </button>
          </div>
        </nav>
      </header>

      <main className="main-content">
        <Outlet />
      </main>
    </div>
  );
}
