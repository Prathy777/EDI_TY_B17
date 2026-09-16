import { useState, useEffect } from 'react'
import { incidents as incidentApi } from '../services/api'
import './Incidents.css'

const SEVERITY_ORDER = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 }
const STATE_BADGE = {
  REPORTED: 'badge-reported',
  UNDER_VERIFICATION: 'badge-info',
  CONFIRMED: 'badge-caution',
  ACTIVE: 'badge-active',
  CONTROLLED: 'badge-warning',
  RESOLVED: 'badge-resolved',
  REJECTED: 'badge-rejected',
}

export default function IncidentsPage({ buildingId, onRefresh }) {
  const [list, setList] = useState([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState('all')
  const [actionLoading, setActionLoading] = useState(null)

  const load = async () => {
    try {
      const data = await incidentApi.list(buildingId)
      setList(data.sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)))
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [buildingId])

  // Refresh when parent signals
  useEffect(() => { if (onRefresh) load() }, [onRefresh])

  const doAction = async (id, action) => {
    setActionLoading(`${id}-${action}`)
    try {
      await incidentApi[action](id)
      await load()
    } catch (e) {
      alert(`Action failed: ${e.message}`)
    } finally {
      setActionLoading(null)
    }
  }

  const filtered = filter === 'all'
    ? list
    : list.filter(i => i.state.toLowerCase() === filter)

  const active = list.filter(i => ['ACTIVE', 'CONFIRMED'].includes(i.state)).length

  return (
    <div className="page">
      {active > 0 && (
        <div className="alert-banner">
          <span style={{ fontSize: '1.4rem' }}>🚨</span>
          <div>
            <strong style={{ color: 'var(--danger)' }}>{active} ACTIVE EMERGENCY</strong>
            <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: 2 }}>
              Immediate action required. Verify and manage incidents below.
            </div>
          </div>
        </div>
      )}

      <div className="incidents-header">
        <div className="stat-grid" style={{ marginBottom: 0, gridTemplateColumns: 'repeat(5, 1fr)' }}>
          {[
            { label: 'All', value: list.length, filter: 'all' },
            { label: 'Reported', value: list.filter(i => i.state === 'REPORTED').length, filter: 'reported' },
            { label: 'Active', value: list.filter(i => i.state === 'ACTIVE').length, filter: 'active', cls: 'danger' },
            { label: 'Controlled', value: list.filter(i => i.state === 'CONTROLLED').length, filter: 'controlled', cls: 'warning' },
            { label: 'Resolved', value: list.filter(i => i.state === 'RESOLVED').length, filter: 'resolved', cls: 'success' },
          ].map(s => (
            <div
              key={s.filter}
              className={`stat-card ${s.cls || ''} ${filter === s.filter ? 'selected' : ''}`}
              style={{ cursor: 'pointer', border: filter === s.filter ? '1px solid var(--accent-primary)' : '' }}
              onClick={() => setFilter(s.filter)}
            >
              <div className="stat-label">{s.label}</div>
              <div className="stat-value">{s.value}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-header">
          <span className="card-title">Incident Log</span>
          <button className="btn btn-ghost btn-sm" onClick={load}>↻ Refresh</button>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: 40 }}><div className="spinner" /></div>
        ) : filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)' }}>
            No incidents found.
          </div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Location</th>
                  <th>Severity</th>
                  <th>State</th>
                  <th>Confidence</th>
                  <th>Reported</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(i => (
                  <IncidentRow
                    key={i.id}
                    incident={i}
                    onAction={doAction}
                    loadingKey={actionLoading}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function IncidentRow({ incident: i, onAction, loadingKey }) {
  const isLoading = (action) => loadingKey === `${i.id}-${action}`

  return (
    <tr>
      <td>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <IncidentIcon type={i.type} />
          <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: '0.85rem' }}>{i.type.replace('_', ' ')}</span>
        </div>
      </td>
      <td>
        <div style={{ fontSize: '0.82rem' }}>{i.location_description || i.origin_node || '—'}</div>
      </td>
      <td><SeverityBadge s={i.severity} /></td>
      <td>
        <span className={`badge ${STATE_BADGE[i.state] || 'badge-info'}`}>{i.state.replace('_', ' ')}</span>
      </td>
      <td>
        <ConfidenceBar value={i.confidence} />
      </td>
      <td className="text-muted text-sm">
        {i.reported_at ? new Date(i.reported_at).toLocaleTimeString() : '—'}
      </td>
      <td>
        <div style={{ display: 'flex', gap: 6 }}>
          {i.state === 'REPORTED' && (
            <>
              <button className="btn btn-warning btn-sm" onClick={() => onAction(i.id, 'verify')} disabled={!!loadingKey}>
                {isLoading('verify') ? <span className="spinner" style={{ width: 12, height: 12 }} /> : 'Verify'}
              </button>
              <button className="btn btn-danger btn-sm" onClick={() => onAction(i.id, 'reject')} disabled={!!loadingKey}>Reject</button>
            </>
          )}
          {i.state === 'UNDER_VERIFICATION' && (
            <>
              <button className="btn btn-danger btn-sm" onClick={() => onAction(i.id, 'confirm')} disabled={!!loadingKey}>
                {isLoading('confirm') ? <span className="spinner" style={{ width: 12, height: 12 }} /> : '🚨 Confirm'}
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => onAction(i.id, 'reject')} disabled={!!loadingKey}>Reject</button>
            </>
          )}
          {['CONFIRMED', 'ACTIVE', 'CONTROLLED'].includes(i.state) && (
            <button className="btn btn-success btn-sm" onClick={() => onAction(i.id, 'resolve')} disabled={!!loadingKey}>
              {isLoading('resolve') ? <span className="spinner" style={{ width: 12, height: 12 }} /> : '✓ Resolve'}
            </button>
          )}
        </div>
      </td>
    </tr>
  )
}

function IncidentIcon({ type }) {
  const icons = { FIRE: '🔥', SMOKE: '💨', GAS_LEAK: '☢️', FLOODING: '🌊', MEDICAL_EMERGENCY: '🚑', BLOCKED_CORRIDOR: '🚧', ELECTRICAL_HAZARD: '⚡' }
  return <span style={{ fontSize: '1.1rem' }}>{icons[type] || '⚠️'}</span>
}

function SeverityBadge({ s }) {
  const cls = { CRITICAL: 'badge-emergency', HIGH: 'badge-danger', MEDIUM: 'badge-caution', LOW: 'badge-info' }
  return <span className={`badge ${cls[s] || 'badge-info'}`}>{s}</span>
}

function ConfidenceBar({ value }) {
  const pct = Math.round((value || 0) * 100)
  const color = pct > 80 ? 'var(--danger)' : pct > 50 ? 'var(--warning)' : 'var(--accent-primary)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ width: 60, height: 4, background: 'var(--bg-secondary)', borderRadius: 2, overflow: 'hidden' }}>
        <div style={{ width: `${pct}%`, height: '100%', background: color, borderRadius: 2 }} />
      </div>
      <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{pct}%</span>
    </div>
  )
}
