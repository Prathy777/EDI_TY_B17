import { useEffect, useRef } from 'react'

export default function DashboardPage({ buildingState, incidents, wsEvents, buildingId }) {
  const active   = incidents.filter(i => ['ACTIVE', 'CONFIRMED'].includes(i.state))
  const reported = incidents.filter(i => i.state === 'REPORTED')
  const resolved = incidents.filter(i => i.state === 'RESOLVED')
  const status   = buildingState?.overall_status || 'SAFE'

  const nodes  = buildingState?.nodes || []
  const danger = nodes.filter(n => n.state?.status === 'DANGER').length
  const caution= nodes.filter(n => n.state?.status === 'CAUTION').length

  return (
    <div className="page">
      {/* Emergency Banner */}
      {active.length > 0 && (
        <div className="alert-banner">
          <span style={{ fontSize: '1.6rem', animation: 'pulse-badge 1s infinite' }}>🚨</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 700, fontSize: '1.05rem', color: 'var(--danger)' }}>
              {active.length} ACTIVE EMERGENCY — {active[0]?.type?.replace('_', ' ')}
            </div>
            <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: 2 }}>
              Location: {active[0]?.location_description || active[0]?.origin_node || 'Unknown'} · Severity: {active[0]?.severity}
            </div>
          </div>
          <StatusPill status={status} />
        </div>
      )}

      {/* Stats */}
      <div className="stat-grid">
        <StatCard label="Building Status" value={status} cls={status === 'SAFE' ? 'success' : status === 'CAUTION' ? 'warning' : 'danger'} icon={status === 'SAFE' ? '✅' : '🚨'} />
        <StatCard label="Active Emergencies" value={active.length} cls={active.length > 0 ? 'danger' : ''} icon="🔥" />
        <StatCard label="Pending Reports" value={reported.length} cls={reported.length > 0 ? 'warning' : ''} icon="📋" />
        <StatCard label="Danger Zones" value={danger} cls={danger > 0 ? 'danger' : ''} icon="☠️" />
        <StatCard label="Caution Zones" value={caution} cls={caution > 0 ? 'warning' : ''} icon="⚠️" />
        <StatCard label="Resolved Today" value={resolved.length} cls="success" icon="✓" />
      </div>

      <div className="grid-2">
        {/* Active Incidents */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">🚨 Active Incidents</span>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{active.length} active</span>
          </div>
          {active.length === 0 ? (
            <EmptyState icon="✅" text="No active emergencies" />
          ) : active.map(i => <IncidentRow key={i.id} incident={i} />)}
        </div>

        {/* Live Event Feed */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">⚡ Live Event Feed</span>
            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Real-time WebSocket</span>
          </div>
          <EventFeed events={wsEvents} />
        </div>
      </div>

      <div className="grid-2" style={{ marginTop: 20 }}>
        {/* Building Node Status Summary */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">🏢 Node Status Summary</span>
          </div>
          <NodeStatusGrid nodes={nodes} />
        </div>

        {/* Recent Incidents */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">📋 All Recent Incidents</span>
          </div>
          {incidents.slice(0, 6).map(i => <IncidentRow key={i.id} incident={i} />)}
          {incidents.length === 0 && <EmptyState icon="📋" text="No incidents recorded" />}
        </div>
      </div>
    </div>
  )
}

function StatCard({ label, value, cls, icon }) {
  return (
    <div className={`stat-card ${cls || ''}`}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div className="stat-label">{label}</div>
        <span style={{ fontSize: '1.1rem', opacity: 0.7 }}>{icon}</span>
      </div>
      <div className="stat-value">{value}</div>
    </div>
  )
}

function StatusPill({ status }) {
  const color = status === 'SAFE' ? 'var(--success)' : status === 'CAUTION' ? 'var(--warning)' : 'var(--danger)'
  return (
    <div style={{ padding: '6px 14px', borderRadius: 999, border: `1px solid ${color}`, color, fontWeight: 700, fontSize: '0.8rem' }}>
      {status}
    </div>
  )
}

const STATE_COLOR = { REPORTED: '#818cf8', UNDER_VERIFICATION: '#3b82f6', CONFIRMED: '#f59e0b', ACTIVE: '#ef4444', CONTROLLED: '#f97316', RESOLVED: '#10b981', REJECTED: '#64748b' }

function IncidentRow({ incident: i }) {
  const color = STATE_COLOR[i.state] || '#64748b'
  const icons = { FIRE: '🔥', SMOKE: '💨', GAS_LEAK: '☢️', FLOODING: '🌊', MEDICAL_EMERGENCY: '🚑', ELECTRICAL_HAZARD: '⚡' }
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
      <span style={{ fontSize: '1.1rem' }}>{icons[i.type] || '⚠️'}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 600, fontSize: '0.85rem', color: 'var(--text-primary)' }}>
          {i.type.replace(/_/g, ' ')}
        </div>
        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {i.location_description || i.origin_node || '—'} · {i.severity}
        </div>
      </div>
      <div style={{ textAlign: 'right', flexShrink: 0 }}>
        <div style={{ fontSize: '0.72rem', fontWeight: 700, color, textTransform: 'uppercase', letterSpacing: '0.04em' }}>{i.state.replace('_', ' ')}</div>
        <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: 2 }}>
          {i.reported_at ? new Date(i.reported_at).toLocaleTimeString() : '—'}
        </div>
      </div>
    </div>
  )
}

const EVENT_ICONS = { INCIDENT_CREATED: '🆕', EVACUATION_ALERT: '🚨', GRAPH_UPDATED: '🗺', SENSOR_ALERT: '📡', USER_SAFE: '✅', ROUTE_UPDATED: '🔄', INCIDENT_RESOLVED: '✓', AUTO_INCIDENT_SUGGESTION: '🤖' }

function EventFeed({ events }) {
  const ref = useRef(null)
  return (
    <div ref={ref} style={{ maxHeight: 260, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 6 }}>
      {events.length === 0 ? (
        <EmptyState icon="📡" text="Waiting for events…" />
      ) : events.map((e, idx) => (
        <div key={idx} style={{ display: 'flex', gap: 10, padding: '7px 10px', background: 'var(--bg-secondary)', borderRadius: 8, fontSize: '0.8rem' }}>
          <span style={{ flexShrink: 0 }}>{EVENT_ICONS[e.type] || '•'}</span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: '0.78rem' }}>{e.type}</span>
            {e.message && <div style={{ color: 'var(--text-muted)', fontSize: '0.72rem', marginTop: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.message}</div>}
          </div>
          <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)', flexShrink: 0 }}>
            {e.timestamp ? new Date(e.timestamp).toLocaleTimeString() : ''}
          </span>
        </div>
      ))}
    </div>
  )
}

const NODE_STATUS_COLORS = { SAFE: '#10b981', CAUTION: '#f59e0b', DANGER: '#ef4444', BLOCKED: '#374151', EVACUATING: '#f97316', CLEARED: '#6366f1' }

function NodeStatusGrid({ nodes }) {
  const groups = nodes.reduce((acc, n) => {
    const s = n.state?.status || 'SAFE'
    acc[s] = (acc[s] || 0) + 1
    return acc
  }, {})
  return (
    <div>
      {Object.entries(NODE_STATUS_COLORS).map(([status, color]) => (
        <div key={status} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '8px 0', borderBottom: '1px solid var(--border)' }}>
          <div style={{ width: 10, height: 10, borderRadius: '50%', background: color, flexShrink: 0 }} />
          <span style={{ flex: 1, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>{status}</span>
          <span style={{ fontWeight: 700, color: groups[status] > 0 ? color : 'var(--text-muted)' }}>
            {groups[status] || 0}
          </span>
          <div style={{ width: 80, height: 4, background: 'var(--bg-secondary)', borderRadius: 2 }}>
            <div style={{ width: `${Math.round(((groups[status] || 0) / Math.max(nodes.length, 1)) * 100)}%`, height: '100%', background: color, borderRadius: 2 }} />
          </div>
        </div>
      ))}
    </div>
  )
}

function EmptyState({ icon, text }) {
  return (
    <div style={{ textAlign: 'center', padding: '32px 0', color: 'var(--text-muted)', fontSize: '0.85rem' }}>
      <div style={{ fontSize: '1.6rem', marginBottom: 8 }}>{icon}</div>
      {text}
    </div>
  )
}
