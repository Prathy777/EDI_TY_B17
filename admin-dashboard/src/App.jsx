import { useState, useEffect, useCallback, useRef } from 'react'
import { Sidebar, Header } from './components/Layout'
import LoginPage from './pages/Login'
import DashboardPage from './pages/Dashboard'
import IncidentsPage from './pages/Incidents'
import BuildingMapPage from './pages/BuildingMap'
import SensorsPage from './pages/Sensors'
import SimulationPage from './pages/Simulation'
import { getToken, setToken, buildings, incidents as incidentApi, auth } from './services/api'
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

  // ── Auto-login if token stored ──────────────────────────────────────────────
  useEffect(() => {
    const token = getToken()
    if (token) {
      auth.me().then(me => setUser(me)).catch(() => {})
    }
  }, [])

  // ── Load building state + incidents on login ────────────────────────────────
  useEffect(() => {
    if (!user) return
    loadBuildingState()
    loadIncidents()
  }, [user])

  const loadBuildingState = async () => {
    try {
      const state = await buildings.state(DEMO_BUILDING_ID)
      setBuildingState(state)
    } catch {
      // Backend may not be running — use null state gracefully
    }
  }

  const loadIncidents = async () => {
    try {
      const data = await incidentApi.list(DEMO_BUILDING_ID)
      setIncidents(data)
    } catch {}
  }

  // ── WebSocket connection ─────────────────────────────────────────────────────
  useEffect(() => {
    if (!user) return

    const ws = new ResQWebSocket(
      DEMO_BUILDING_ID,
      handleWsMessage,
      (status) => setWsConnected(status === 'connected'),
    )
    ws.connect()
    wsRef.current = ws

    return () => ws.disconnect()
  }, [user])

  const handleWsMessage = useCallback((msg) => {
    setWsEvents(prev => [msg, ...prev].slice(0, 100))

    switch (msg.type) {
      case 'BUILDING_STATE':
        setBuildingState(msg.data)
        break
      case 'GRAPH_UPDATED':
      case 'GRAPH_DELTA':
        // Reload building state to get fresh data
        loadBuildingState()
        break
      case 'INCIDENT_CREATED':
      case 'INCIDENT_UPDATED':
      case 'INCIDENT_RESOLVED':
        setIncidentRefresh(n => n + 1)
        loadIncidents()
        break
      case 'EVACUATION_ALERT':
        loadIncidents()
        break
      case 'USER_SAFE':
        // Could show a toast
        break
    }
  }, [])

  const handleLogin = (data) => {
    setUser({ id: data.user_id, name: data.name, role: data.role })
  }

  const buildingStatus = buildingState?.overall_status || 'SAFE'
  const activeIncidents = incidents.filter(i => ['ACTIVE', 'CONFIRMED'].includes(i.state)).length

  if (!user) {
    return <LoginPage onLogin={handleLogin} />
  }

  const renderPage = () => {
    switch (currentPage) {
      case 'dashboard':
        return <DashboardPage buildingState={buildingState} incidents={incidents} wsEvents={wsEvents} buildingId={DEMO_BUILDING_ID} />
      case 'incidents':
        return <IncidentsPage buildingId={DEMO_BUILDING_ID} onRefresh={incidentRefresh} />
      case 'building-map':
        return <BuildingMapPage buildingState={buildingState} buildingId={DEMO_BUILDING_ID} incidents={incidents} onBuildingStateChange={setBuildingState} onIncidentsChange={setIncidents} />
      case 'sensors':
        return <SensorsPage buildingId={DEMO_BUILDING_ID} />
      case 'simulation':
        return <SimulationPage buildingId={DEMO_BUILDING_ID} incidents={incidents} />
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
        <Header currentPage={currentPage} wsConnected={wsConnected} />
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
