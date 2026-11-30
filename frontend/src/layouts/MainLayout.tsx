import { User } from 'lucide-react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth-context';
import { DEFAULT_DEV_USER } from '../lib/auth-validation';
import './MainLayout.css';

export function MainLayout() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const currentUser = user ?? DEFAULT_DEV_USER;
  const fullName =
    [currentUser.first_name, currentUser.last_name].filter(Boolean).join(' ') ||
    currentUser.email;

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `main-nav__link${isActive ? ' main-nav__link--active' : ''}`;

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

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
              <NavLink to="/projects" className={navLinkClass}>
                Projects
              </NavLink>
              <NavLink to="/jobs" className={navLinkClass}>
                Jobs
              </NavLink>
              {/* shortcut: no /exports route in router.tsx yet, swap to NavLink when Export page route is added */}
              <span
                className="main-nav__link main-nav__link--disabled"
                aria-disabled="true"
              >
                Export Datasets
              </span>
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
                <span className="main-nav__user-email">{currentUser.email}</span>
              </span>
            </Link>
            <button
              type="button"
              className="main-nav__logout"
              onClick={handleLogout}
            >
              Logout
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
