import { useState, useEffect, useCallback, useRef } from 'react'
import { Sidebar, Header } from './components/Layout'
import LoginPage from './pages/Login'
import DashboardPage from './pages/Dashboard'
import IncidentsPage from './pages/Incidents'
import BuildingMapPage from './pages/BuildingMap'
import SensorsPage from './pages/Sensors'
import SimulationPage from './pages/Simulation'
import OccupancyPage from './pages/Occupancy'
import OccupantPage from './pages/Occupant'
import { getToken, clearToken, buildings, incidents as incidentApi, auth, audit } from './services/api'
import { ResQWebSocket } from './services/api'
import './index.css'

const DEMO_BUILDING_ID = 'bldg_001'

export default function App() {
  const [user, setUser]               = useState(null)
  const [currentPage, setCurrentPage] = useState('dashboard')
  const [buildingState, setBuildingState] = useState(null)
  const [incidents, setIncidents]     = useState([])
  const [wsConnected, setWsConnected] = useState(false)
  const [wsEvents, setWsEvents]       = useState([])
  const [incidentRefresh, setIncidentRefresh] = useState(0)

  const wsRef = useRef(null)
  const activeBuildingId = user?.building_id || DEMO_BUILDING_ID

  // ── Auto-login if token stored ──────────────────────────────────────────────
  useEffect(() => {
    const token = getToken()
    if (token) {
      auth.me().then(me => setUser(me)).catch(() => clearToken())
    }
  }, [])

  // ── Load building state + incidents on login ────────────────────────────────
  useEffect(() => {
    if (!user) return
    loadBuildingState(activeBuildingId)
    loadIncidents(activeBuildingId)
  }, [user, activeBuildingId])

  const loadBuildingState = async (buildingId = activeBuildingId) => {
    try {
      const state = await buildings.state(buildingId)
      setBuildingState(state)
    } catch {
      // Backend may not be running — use null state gracefully
    }
  }

  const loadIncidents = async (buildingId = activeBuildingId) => {
    try {
      const data = await incidentApi.list(buildingId)
      setIncidents(data)
    } catch {}
  }

  // ── WebSocket connection ─────────────────────────────────────────────────────
  useEffect(() => {
    if (!user) return

    const ws = new ResQWebSocket(
      activeBuildingId,
      handleWsMessage,
      (status) => setWsConnected(status === 'connected'),
    )
    ws.connect()
    wsRef.current = ws

    return () => ws.disconnect()
  }, [user, activeBuildingId])

  const handleWsMessage = useCallback((msg) => {
    setWsEvents(prev => [msg, ...prev].slice(0, 100))

    switch (msg.type) {
      case 'BUILDING_STATE':
        setBuildingState(msg.data)
        break
      case 'GRAPH_UPDATED':
      case 'GRAPH_DELTA':
      case 'ROOM_OCCUPANCY_UPDATED':
      case 'LINK_CAPACITY_UPDATED':
        // Reload building state to get fresh data
        loadBuildingState(activeBuildingId)
        break
      case 'INCIDENT_CREATED':
      case 'INCIDENT_UPDATED':
      case 'INCIDENT_RESOLVED':
        setIncidentRefresh(n => n + 1)
        loadIncidents(activeBuildingId)
        break
      case 'EVACUATION_ALERT':
        loadIncidents(activeBuildingId)
        break
      case 'EVACUATION_ALLOCATION':
        setIncidentRefresh(n => n + 1)
        break
      case 'USER_SAFE':
        // Could show a toast
        break
    }
  }, [activeBuildingId])

  const handleLogin = (data) => {
    setUser({ id: data.user_id, name: data.name, role: data.role, building_id: data.building_id || activeBuildingId })
  }

  const handleLogout = async () => {
    try { await auth.logout() } catch { clearToken() }
    setUser(null)
    setBuildingState(null)
    setIncidents([])
  }

  const buildingStatus = buildingState?.overall_status || 'SAFE'
  const activeIncidents = incidents.filter(i => ['ACTIVE', 'CONFIRMED'].includes(i.state)).length

  if (!user) {
    return <LoginPage onLogin={handleLogin} />
  }

  if (user.role === 'USER' || user.role === 'OCCUPANT') {
    return <OccupantPage user={user} wsEvents={wsEvents} onLogout={handleLogout} />
  }

  const renderPage = () => {
    switch (currentPage) {
      case 'dashboard':
        return <DashboardPage buildingState={buildingState} incidents={incidents} wsEvents={wsEvents} buildingId={activeBuildingId} />
      case 'incidents':
        return <IncidentsPage buildingId={activeBuildingId} onRefresh={incidentRefresh} />
      case 'building-map':
        return <BuildingMapPage buildingState={buildingState} buildingId={activeBuildingId} incidents={incidents} onBuildingStateChange={setBuildingState} onIncidentsChange={setIncidents} />
      case 'sensors':
        return <SensorsPage buildingId={activeBuildingId} />
      case 'simulation':
        return <SimulationPage buildingId={activeBuildingId} incidents={incidents} />
      case 'occupancy':
        return <OccupancyPage buildingId={activeBuildingId} buildingState={buildingState} incidents={incidents} wsEvents={wsEvents} />
      case 'audit-log':
        return <AuditLogPage buildingId={activeBuildingId} />
      case 'history':
        return <HistoryPage buildingId={activeBuildingId} />
      default:
        return <DashboardPage buildingState={buildingState} incidents={incidents} wsEvents={wsEvents} buildingId={DEMO_BUILDING_ID} />
    }
  }

  return (
    <div className="app-layout">
      <Sidebar
        currentPage={currentPage}
        onNavigate={setCurrentPage}
        buildingStatus={buildingStatus}
        activeIncidents={activeIncidents}
      />
      <div className="main-content">
        <Header currentPage={currentPage} wsConnected={wsConnected} onLogout={handleLogout} />
        {renderPage()}
      </div>
    </div>
  )
}

function AuditLogPage({ buildingId }) {
  const [events, setEvents] = useState([])
  const [error, setError] = useState('')
  useEffect(() => { audit.trail(buildingId).then(setEvents).catch(e => setError(e.message)) }, [buildingId])
  return (
    <div className="page">
      <div className="card">
        <div className="card-header">
          <span className="card-title">Building event history</span>
          <span className="badge badge-info">{events.length} recorded</span>
        </div>
        {events.length === 0 ? (
          <div className="empty-state">
            <strong>No audit events recorded</strong>
            <span>Operator actions and drill events will appear here after they are recorded.</span>
          </div>
        ) : (
          <div className="event-history">
            {events.map((event, index) => (
              <div className="event-history-row" key={`${event.type || 'event'}-${event.timestamp || index}-${index}`}>
                <span className="event-history-mark" />
                <div className="event-history-content">
                  <strong>{String(event.action || 'Building update').replace(/_/g, ' ')}</strong>
                  <span>{event.actor_type || 'SYSTEM'} · {JSON.stringify(event.details)}</span>
                </div>
                <time>{event.timestamp ? new Date(event.timestamp).toLocaleString('en-IN') : ''}</time>
              </div>
            ))}
          </div>
        )}
      </div>
      {error && <p role="alert">Could not load audit trail: {error}</p>}
    </div>
  )
}

function HistoryPage({ buildingId }) {
  const [history, setHistory] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { audit.history(buildingId).then(setHistory).catch(e => setError(e.message)) }, [buildingId])
  const download = async () => {
    try {
      const token = getToken()
      const response = await fetch(audit.reportUrl(buildingId), { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      if (!response.ok) throw new Error((await response.json()).detail || 'Report export failed')
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a'); link.href = url; link.download = `resq-report-${buildingId}.csv`; link.click(); URL.revokeObjectURL(url)
    } catch (e) { setError(e.message) }
  }
  return <div className="page"><div className="card"><div className="card-header"><span className="card-title">Incident & evacuation history</span><button className="btn btn-primary" onClick={download}>Download CSV report</button></div>
    {error && <p role="alert">{error}</p>}{!history ? <p>Loading history…</p> : <>
      <h3>Incidents ({history.incidents.length})</h3><div className="table-wrap"><table><thead><tr><th>Type</th><th>Mode</th><th>Severity</th><th>Status</th><th>Origin</th><th>Reported</th><th>Resolved</th></tr></thead><tbody>{history.incidents.map(i => <tr key={i.id}><td>{i.type}</td><td>{i.drill ? 'DRILL' : 'LIVE'}</td><td>{i.severity}</td><td>{i.state}</td><td>{i.origin_node || '—'}</td><td>{new Date(i.reported_at).toLocaleString()}</td><td>{i.resolved_at ? new Date(i.resolved_at).toLocaleString() : '—'}</td></tr>)}</tbody></table></div>
      <h3>Evacuation sessions ({history.evacuations.length})</h3><div className="table-wrap"><table><thead><tr><th>Incident</th><th>Status</th><th>Start</th><th>Exit / target</th><th>Started</th><th>Safe at</th></tr></thead><tbody>{history.evacuations.map(s => <tr key={s.id}><td>{s.incident_id?.slice(0, 8) || '—'}</td><td>{s.status}</td><td>{s.start_node || '—'}</td><td>{s.target_node || '—'}</td><td>{new Date(s.started_at).toLocaleString()}</td><td>{s.safe_at ? new Date(s.safe_at).toLocaleString() : '—'}</td></tr>)}</tbody></table></div>
      <h3>Route plan versions ({history.allocations.length})</h3><ul>{history.allocations.map((a, i) => <li key={`${a.incident_id}-${a.version}-${i}`}>{a.created_at ? new Date(a.created_at).toLocaleString() : ''} · incident {a.incident_id.slice(0, 8)} · v{a.version} · {a.assigned}/{a.requested} assigned · {a.feasible ? 'feasible' : 'infeasible'}</li>)}</ul>
    </>}</div></div>
}
