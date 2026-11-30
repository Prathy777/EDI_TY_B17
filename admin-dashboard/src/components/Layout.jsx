import { useState, useEffect } from 'react'
import './Layout.css'

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: '⬡', section: 'MONITOR' },
  { id: 'incidents', label: 'Incidents', icon: '🚨', section: 'MONITOR', badgeKey: 'activeIncidents' },
  { id: 'building-map', label: 'Building Map', icon: '🏢', section: 'MONITOR' },
  { id: 'sensors', label: 'Sensors', icon: '📡', section: 'MONITOR' },
  { id: 'occupancy', label: 'Occupancy & Routes', icon: '↗', section: 'MONITOR' },
  { id: 'simulation', label: 'Simulation', icon: '🎬', section: 'CONTROL' },
  { id: 'history', label: 'History & Reports', icon: '🗂️', section: 'CONTROL' },
  { id: 'audit-log', label: 'Audit Trail', icon: '📋', section: 'CONTROL' },
]

export function Sidebar({ currentPage, onNavigate, buildingStatus, activeIncidents }) {
  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <div className="sidebar-logo-icon">🆘</div>
        <div className="sidebar-logo-text">
          <span className="sidebar-logo-name">ResQ</span>
          <span className="sidebar-logo-sub">Admin Dashboard</span>
        </div>
      </div>

      <nav className="sidebar-nav">
        {['MONITOR', 'CONTROL'].map(section => (
          <div key={section}>
            <div className="nav-section-label">{section}</div>
            {NAV_ITEMS.filter(i => i.section === section).map(item => (
              <button
                key={item.id}
                className={`nav-item ${currentPage === item.id ? 'active' : ''}`}
                onClick={() => onNavigate(item.id)}
              >
                <span className="nav-item-icon">{item.icon}</span>
                {item.label}
                {item.badgeKey && activeIncidents > 0 && (
                  <span className="nav-item-badge">{activeIncidents}</span>
                )}
              </button>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="sidebar-building-status">
          <span className={`conn-dot ${buildingStatus === 'SAFE' ? 'connected' : 'disconnected'}`} />
          <div>
            <div className="sidebar-building-name">Engineering Block A</div>
            <div className="sidebar-building-status-text">{buildingStatus}</div>
          </div>
        </div>
      </div>
    </aside>
  )
}

export function Header({ currentPage, wsConnected, onLogout }) {
  const [time, setTime] = useState(new Date())
  useEffect(() => {
    const t = setInterval(() => setTime(new Date()), 1000)
    return () => clearInterval(t)
  }, [])

  const pageLabel = NAV_ITEMS.find(i => i.id === currentPage)?.label || ''

  return (
    <header className="header">
      <div className="header-title">{pageLabel}</div>
      <div className="header-right">
        <div className="header-conn">
          <span className={`conn-dot ${wsConnected ? 'connected' : 'disconnected'}`} />
          {wsConnected ? 'Live' : 'Disconnected'}
        </div>
        <div className="header-time">
          {time.toLocaleTimeString('en-IN', { hour12: false })}
        </div>
        <button className="btn btn-ghost" onClick={onLogout} aria-label="Sign out">Sign out</button>
      </div>
    </header>
  )
}
