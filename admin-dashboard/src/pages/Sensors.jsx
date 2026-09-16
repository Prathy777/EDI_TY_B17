import { useState, useEffect } from 'react'
import { sensors as sensorApi } from '../services/api'

const SENSOR_ICONS = { SMOKE: '💨', TEMPERATURE: '🌡️', GAS: '☢️', MOTION: '🏃', WATER_LEVEL: '🌊', DOOR: '🚪' }

export default function SensorsPage({ buildingId }) {
  const [sensorList, setSensorList] = useState([])
  const [loading, setLoading] = useState(true)

  const load = async () => {
    try {
      const data = await sensorApi.status(buildingId)
      setSensorList(data)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [buildingId])

  const alerting = sensorList.filter(s => s.alert).length
  const normal = sensorList.filter(s => !s.alert).length

  return (
    <div className="page">
      <div className="stat-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>
        <div className="stat-card">
          <div className="stat-label">Total Sensors</div>
          <div className="stat-value">{sensorList.length}</div>
        </div>
        <div className="stat-card success">
          <div className="stat-label">Normal</div>
          <div className="stat-value" style={{ color: 'var(--success)' }}>{normal}</div>
        </div>
        <div className="stat-card danger">
          <div className="stat-label">Alerting</div>
          <div className="stat-value" style={{ color: 'var(--danger)' }}>{alerting}</div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <span className="card-title">📡 Live Sensor Status</span>
          <button className="btn btn-ghost btn-sm" onClick={load}>↻ Refresh</button>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: 40 }}><div className="spinner" /></div>
        ) : sensorList.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)', fontSize: '0.88rem' }}>
            No sensor data yet. Start the IoT simulator or trigger a simulation event.
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 14 }}>
            {sensorList.map(s => <SensorCard key={s.sensor_id} sensor={s} />)}
          </div>
        )}
      </div>
    </div>
  )
}

function SensorCard({ sensor: s }) {
  const isAlert = s.alert
  const icon = SENSOR_ICONS[s.sensor_type] || '📡'
  const color = isAlert ? 'var(--danger)' : 'var(--success)'
  const bgColor = isAlert ? 'var(--danger-dim)' : 'var(--success-dim)'
  const borderColor = isAlert ? 'rgba(239,68,68,0.3)' : 'rgba(16,185,129,0.2)'

  return (
    <div style={{
      background: 'var(--bg-secondary)',
      border: `1px solid ${borderColor}`,
      borderRadius: 'var(--radius-md)',
      padding: 16,
      position: 'relative',
      overflow: 'hidden',
      transition: 'var(--transition)',
    }}>
      {isAlert && (
        <div style={{
          position: 'absolute', top: 0, left: 0, right: 0, height: 2,
          background: 'var(--danger)',
        }} />
      )}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: '1.2rem' }}>{icon}</span>
          <div>
            <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-secondary)' }}>
              {s.sensor_type}
            </div>
            <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
              {s.node_id}
            </div>
          </div>
        </div>
        <span className={`badge ${isAlert ? 'badge-danger' : 'badge-safe'}`}>
          {isAlert ? '⚠ ALERT' : '✓ OK'}
        </span>
      </div>

      <div style={{ fontSize: '1.6rem', fontWeight: 700, color, marginBottom: 4 }}>
        {typeof s.value === 'number' ? s.value.toFixed(3) : s.value}
      </div>

      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', fontFamily: 'JetBrains Mono' }}>
        {s.sensor_id}
      </div>
      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: 4 }}>
        {s.timestamp ? new Date(s.timestamp).toLocaleTimeString() : '—'}
      </div>
    </div>
  )
}
