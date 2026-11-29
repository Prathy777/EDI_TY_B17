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
import { getToken, clearToken, buildings, incidents as incidentApi, auth } from './services/api'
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
        return <AuditLogPage events={wsEvents} />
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

function AuditLogPage({ events }) {
  return (
    <div className="page">
      <div className="card">
        <div className="card-header">
          <span className="card-title">Building event history</span>
          <span className="badge badge-info">{events.length} this session</span>
        </div>
        {events.length === 0 ? (
          <div className="empty-state">
            <strong>No live events received</strong>
            <span>Building updates will appear here when the ResQ server sends them.</span>
          </div>
        ) : (
          <div className="event-history">
            {events.map((event, index) => (
              <div className="event-history-row" key={`${event.type || 'event'}-${event.timestamp || index}-${index}`}>
                <span className="event-history-mark" />
                <div className="event-history-content">
                  <strong>{String(event.type || 'Building update').replace(/_/g, ' ')}</strong>
                  <span>{event.message || event.data?.message || event.data?.location_description || 'ResQ building state update'}</span>
                </div>
                <time>{event.timestamp ? new Date(event.timestamp).toLocaleTimeString('en-IN', { hour12: false }) : 'Live'}</time>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
