import { useQuery } from '@tanstack/react-query'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { getMe, logout } from '../api/client'

function UserIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="8" r="4" />
      <path d="M4 21c1-4 4-6 8-6s7 2 8 6" />
    </svg>
  )
}

export default function Layout() {
  const navigate = useNavigate()
  const me = useQuery({ queryKey: ['me'], queryFn: getMe })
  const fullName = me.data ? `${me.data.first_name} ${me.data.last_name}`.trim() || me.data.email : '…'

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">LABEL SPACE</span>
        <nav aria-label="Main">
          <NavLink to="/overview" className="nav">Overview</NavLink>
          <NavLink to="/projects" className="nav">Projects</NavLink>
          <NavLink to="/jobs" className="nav">Jobs</NavLink>
          <NavLink to="/profile" className="nav">Profile Setting</NavLink>
        </nav>
        <div className="userbox">
          <span className="chip">
            <UserIcon />
            <span>
              <b>{fullName}</b>
              <small>{me.data?.email}</small>
            </span>
          </span>
          <button type="button" className="logout" onClick={() => { logout(); navigate('/login') }}>Logout</button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </div>
  )
}
