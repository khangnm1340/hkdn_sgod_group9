import { useMutation } from '@tanstack/react-query';
import {
  Building2,
  Check,
  ChevronDown,
  Mail,
  Plus,
  Settings,
  User,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth-context';
import { useOrg } from '../lib/org-context';
import './MainLayout.css';

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();
  const {
    organizations,
    activeOrg,
    activeRole,
    incomingInvitations,
    setActiveOrgId,
  } = useOrg();

  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!isUserMenuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setIsUserMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsUserMenuOpen(false);
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isUserMenuOpen]);

  const logoutMutation = useMutation({
    mutationFn: logout,
    onSettled: () => navigate('/', { replace: true }),
  });

  if (!user) return null;

  const fullName =
    [user.first_name, user.last_name].filter(Boolean).join(' ') || user.email;

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `main-nav__link${isActive ? ' main-nav__link--active' : ''}`;
  const isJobsRoute =
    location.pathname === '/jobs' || location.pathname.includes('/jobs');

  const handleSelectWorkspace = (orgId: string | null) => {
    setActiveOrgId(orgId);
    setIsUserMenuOpen(false);
    if (orgId === null && location.pathname === '/organization') {
      navigate('/tasks');
    }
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
            </div>
          </div>

          <div className="main-nav__right">
            {activeOrg ? (
              <Link
                to="/organization"
                className="main-nav__org-chip"
                title={`Active organization: ${activeOrg.name} (${activeRole ?? 'member'})`}
              >
                <Building2 size={14} aria-hidden="true" />
                <span>{activeOrg.name}</span>
              </Link>
            ) : null}

            <div className="main-nav__user-menu" ref={menuRef}>
              <button
                type="button"
                className="main-nav__user"
                aria-haspopup="menu"
                aria-expanded={isUserMenuOpen}
                onClick={() => setIsUserMenuOpen((open) => !open)}
              >
                <User size={16} aria-hidden="true" />
                <span className="main-nav__user-info">
                  <span className="main-nav__user-name">{fullName}</span>
                  <span className="main-nav__user-email">{user.email}</span>
                </span>
                {incomingInvitations.length > 0 ? (
                  <span className="main-nav__dot" aria-label="Pending invitations" />
                ) : null}
                <ChevronDown size={14} aria-hidden="true" />
              </button>

              {isUserMenuOpen ? (
                <div className="user-menu-dropdown" role="menu" aria-label="User and Organization menu">
                  <div className="user-menu-dropdown__section">
                    <div className="user-menu-dropdown__label">Organization</div>
                    <button
                      type="button"
                      role="menuitemradio"
                      aria-checked={activeOrg === null}
                      className={`user-menu-dropdown__item${
                        activeOrg === null ? ' user-menu-dropdown__item--active' : ''
                      }`}
                      onClick={() => handleSelectWorkspace(null)}
                    >
                      <span>Personal workspace</span>
                      {activeOrg === null ? <Check size={14} aria-hidden="true" /> : null}
                    </button>

                    {organizations.map((org) => {
                      const isCurrent = activeOrg?.id === org.id;
                      return (
                        <button
                          key={org.id}
                          type="button"
                          role="menuitemradio"
                          aria-checked={isCurrent}
                          className={`user-menu-dropdown__item${
                            isCurrent ? ' user-menu-dropdown__item--active' : ''
                          }`}
                          onClick={() => handleSelectWorkspace(org.id)}
                        >
                          <span className="user-menu-dropdown__org-name">{org.name}</span>
                          {isCurrent ? <Check size={14} aria-hidden="true" /> : null}
                        </button>
                      );
                    })}

                    <div className="user-menu-dropdown__divider" />

                    {activeOrg ? (
                      <Link
                        to="/organization"
                        role="menuitem"
                        className="user-menu-dropdown__item"
                        onClick={() => setIsUserMenuOpen(false)}
                      >
                        <span className="user-menu-dropdown__item-left">
                          <Building2 size={14} aria-hidden="true" />
                          Organization
                        </span>
                      </Link>
                    ) : null}

                    <Link
                      to="/organizations/create"
                      role="menuitem"
                      className="user-menu-dropdown__item"
                      onClick={() => setIsUserMenuOpen(false)}
                    >
                      <span className="user-menu-dropdown__item-left">
                        <Plus size={14} aria-hidden="true" />
                        Create
                      </span>
                    </Link>
                  </div>

                  <div className="user-menu-dropdown__divider" />

                  <div className="user-menu-dropdown__section">
                    <Link
                      to="/invitations"
                      role="menuitem"
                      className="user-menu-dropdown__item"
                      onClick={() => setIsUserMenuOpen(false)}
                    >
                      <span className="user-menu-dropdown__item-left">
                        <Mail size={14} aria-hidden="true" />
                        Invitations
                      </span>
                      {incomingInvitations.length > 0 ? (
                        <span className="user-menu-dropdown__badge">
                          {incomingInvitations.length}
                        </span>
                      ) : null}
                    </Link>

                    <Link
                      to="/profile"
                      role="menuitem"
                      className="user-menu-dropdown__item"
                      onClick={() => setIsUserMenuOpen(false)}
                    >
                      <span className="user-menu-dropdown__item-left">
                        <Settings size={14} aria-hidden="true" />
                        Profile Settings
                      </span>
                    </Link>
                  </div>
                </div>
              ) : null}
            </div>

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
