import { useState } from 'react'
import { sensors as sensorApi, incidents as incidentApi } from '../services/api'
import './Simulation.css'

const INCIDENT_TYPES = ['FIRE', 'SMOKE', 'GAS_LEAK', 'FLOODING', 'ELECTRICAL_HAZARD']
const SEVERITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']

// Nodes from demo building
const DEMO_NODES = [
  { id: 'n_lab204',   label: 'Lab 204 (Floor 2)' },
  { id: 'n_corrA',    label: 'Corridor A (Floor 2)' },
  { id: 'n_corrB',    label: 'Corridor B (Floor 2)' },
  { id: 'n_201',      label: 'Room 201 (Floor 2)' },
  { id: 'n_junc_f2',  label: 'Junction F2' },
  { id: 'n_stairA_f2',label: 'Staircase A (Floor 2)' },
  { id: 'n_stairB_f2',label: 'Staircase B (Floor 2)' },
  { id: 'n_exitA',    label: 'Exit A – East (GF)' },
  { id: 'n_exitB',    label: 'Exit B – West (GF)' },
]

const DEMO_EDGES = [
  { id: 'e_corrA_junc', label: 'Corridor A → Junction' },
  { id: 'e_corrB_junc', label: 'Corridor B → Junction' },
  { id: 'e_junc_stairA_f2', label: 'Junction → Staircase A' },
  { id: 'e_stairA_f2_f1', label: 'Staircase A: F2→F1' },
  { id: 'e_stairA_gf_exitA', label: 'Staircase A GF → Exit A' },
]

const PRESET_SCENARIOS = [
  {
    id: 'fire_lab204',
    label: '🔥 Fire in Lab 204',
    description: 'Fire detected in Lab 204. Smoke sensor + temperature sensor both trigger.',
    steps: [
      { label: 'Phase 1 — Fire ignites in Lab 204', incident_type: 'FIRE', origin_node: 'n_lab204', severity: 'HIGH', delay_s: 0 },
      { label: 'Phase 2 — Smoke spreads to Corridor A (30s)', incident_type: 'SMOKE', origin_node: 'n_corrA', severity: 'MEDIUM', delay_s: 30 },
    ],
  },
  {
    id: 'gas_leak',
    label: '☢️ Gas Leak in Lab 204',
    description: 'Gas leak detected via chemical sensor.',
    steps: [
      { label: 'Phase 1 — Gas leak detected', incident_type: 'GAS_LEAK', origin_node: 'n_lab204', severity: 'CRITICAL', delay_s: 0 },
    ],
  },
  {
    id: 'flooding',
    label: '🌊 Flooding — Ground Floor',
    description: 'Water level sensor triggers in ground floor zone.',
    steps: [
      { label: 'Phase 1 — Flooding detected', incident_type: 'FLOODING', origin_node: 'n_exitA', severity: 'HIGH', delay_s: 0 },
    ],
  },
]

export default function SimulationPage({ buildingId, incidents }) {
  const [incidentType, setIncidentType] = useState('FIRE')
  const [originNode, setOriginNode] = useState('n_lab204')
  const [severity, setSeverity] = useState('HIGH')
  const [autoConfirm, setAutoConfirm] = useState(true)
  const [loading, setLoading] = useState(false)
  const [log, setLog] = useState([])
  const [blockNode, setBlockNode] = useState('n_corrA')
  const [blockEdge, setBlockEdge] = useState('')
  const [activeIncident, setActiveIncident] = useState('')
  const [scenarioRunning, setScenarioRunning] = useState(false)
  const [drillMode, setDrillMode] = useState(false)

  const addLog = (msg, type = 'info') => {
    const ts = new Date().toLocaleTimeString()
    setLog(prev => [{ ts, msg, type, id: Date.now() }, ...prev].slice(0, 50))
  }

  const triggerEvent = async () => {
    setLoading(true)
    try {
      const result = await sensorApi.simulate({
        building_id: buildingId,
        incident_type: incidentType,
        origin_node: originNode,
        severity,
        auto_confirm: autoConfirm,
        drill_mode: drillMode,
        description: `${drillMode ? '[DRILL]' : '[ADMIN SIM]'} ${incidentType} at ${originNode}`,
      })
      addLog(`✅ ${incidentType} simulated at ${originNode} → incident ${result.incident_id?.slice(0, 8)}… [${result.incident_state}]`, 'success')
      setActiveIncident(result.incident_id)
    } catch (e) {
      addLog(`❌ Simulation failed: ${e.message}`, 'error')
    } finally {
      setLoading(false)
    }
  }

  const blockPath = async () => {
    if (!activeIncident) { addLog('⚠️ No active incident selected', 'warning'); return }
    try {
      await incidentApi.blockPath(activeIncident, blockNode || null, blockEdge || null)
      addLog(`🚧 Path blocked — node: ${blockNode || '—'}, edge: ${blockEdge || '—'}`, 'warning')
    } catch (e) {
      addLog(`❌ Block failed: ${e.message}`, 'error')
    }
  }

  const runScenario = async (scenario) => {
    setScenarioRunning(true)
    addLog(`🎬 Starting scenario: ${scenario.label}`, 'info')
    let lastIncidentId = ''
    for (const step of scenario.steps) {
      if (step.delay_s > 0) {
        addLog(`⏳ Waiting ${step.delay_s}s — ${step.label}…`, 'info')
        await new Promise(r => setTimeout(r, step.delay_s * 1000))
      }
      addLog(`📌 ${step.label}`, 'info')
      try {
        const result = await sensorApi.simulate({
          building_id: buildingId,
          incident_type: step.incident_type,
          origin_node: step.origin_node,
          severity: step.severity,
          auto_confirm: true,
          drill_mode: drillMode,
          description: `${drillMode ? '[DRILL]' : '[SCENARIO]'} ${step.label}`,
        })
        addLog(`✅ ${step.incident_type} confirmed at ${step.origin_node}`, 'success')
        lastIncidentId = result.incident_id
      } catch (e) {
        addLog(`❌ Step failed: ${e.message}`, 'error')
      }
    }
    setActiveIncident(lastIncidentId)
    addLog(`🏁 Scenario complete: ${scenario.label}`, 'success')
    setScenarioRunning(false)
  }

  const activeIncidents = incidents?.filter(i => ['ACTIVE', 'CONFIRMED'].includes(i.state)) || []

  return (
    <div className="page">
      <div className="grid-2" style={{ alignItems: 'start' }}>

        {/* Left: Controls */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>

          <div className="card">
            <label style={{ display: 'flex', alignItems: 'center', gap: 10, fontWeight: 600 }}>
              <input type="checkbox" checked={drillMode} onChange={e => setDrillMode(e.target.checked)} />
              Training drill mode
            </label>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', marginBottom: 0 }}>Drill events are labeled and recorded separately, but still update the shared demo building and connected clients. Use only in a test building.</p>
          </div>

          {/* Custom Event */}
          <div className="card">
            <div className="card-header">
              <span className="card-title">⚡ Trigger Custom Event</span>
            </div>
            <div className="form-group">
              <label className="form-label">Disaster Type</label>
              <select className="form-select" value={incidentType} onChange={e => setIncidentType(e.target.value)}>
                {INCIDENT_TYPES.map(t => <option key={t}>{t}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Origin Node</label>
              <select className="form-select" value={originNode} onChange={e => setOriginNode(e.target.value)}>
                {DEMO_NODES.map(n => <option key={n.id} value={n.id}>{n.label}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Severity</label>
              <select className="form-select" value={severity} onChange={e => setSeverity(e.target.value)}>
                {SEVERITIES.map(s => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div className="form-group" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <input type="checkbox" id="auto-confirm" checked={autoConfirm} onChange={e => setAutoConfirm(e.target.checked)} />
              <label htmlFor="auto-confirm" style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', cursor: 'pointer' }}>
                Auto-confirm (skip verification)
              </label>
            </div>
            <button className="btn btn-danger btn-lg" style={{ width: '100%' }} onClick={triggerEvent} disabled={loading || scenarioRunning}>
              {loading ? <><span className="spinner" style={{ width: 16, height: 16 }} /> Processing…</> : '🚨 Trigger Event'}
            </button>
          </div>

          {/* Block Path */}
          <div className="card">
            <div className="card-header">
              <span className="card-title">🚧 Block Path</span>
            </div>
            <div className="form-group">
              <label className="form-label">Active Incident</label>
              <select className="form-select" value={activeIncident} onChange={e => setActiveIncident(e.target.value)}>
                <option value="">— select incident —</option>
                {activeIncidents.map(i => (
                  <option key={i.id} value={i.id}>{i.type} at {i.origin_node} ({i.id.slice(0, 8)}…)</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Block Node</label>
              <select className="form-select" value={blockNode} onChange={e => setBlockNode(e.target.value)}>
                <option value="">— none —</option>
                {DEMO_NODES.map(n => <option key={n.id} value={n.id}>{n.label}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Block Edge</label>
              <select className="form-select" value={blockEdge} onChange={e => setBlockEdge(e.target.value)}>
                <option value="">— none —</option>
                {DEMO_EDGES.map(e => <option key={e.id} value={e.id}>{e.label}</option>)}
              </select>
            </div>
            <button className="btn btn-warning" style={{ width: '100%' }} onClick={blockPath} disabled={scenarioRunning}>
              🚧 Block Selected Path
            </button>
          </div>

          {/* Preset Scenarios */}
          <div className="card">
            <div className="card-header">
              <span className="card-title">🎬 Preset Scenarios</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {PRESET_SCENARIOS.map(s => (
                <div key={s.id} className="scenario-card">
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.88rem', color: 'var(--text-primary)' }}>{s.label}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 3 }}>{s.description}</div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: 4 }}>
                      {s.steps.length} phase{s.steps.length > 1 ? 's' : ''} · {s.steps.reduce((a, b) => Math.max(a, b.delay_s), 0) + 5}s total
                    </div>
                  </div>
                  <button
                    className="btn btn-primary btn-sm"
                    style={{ flexShrink: 0 }}
                    onClick={() => runScenario(s)}
                    disabled={scenarioRunning || loading}
                  >
                    {scenarioRunning ? <span className="spinner" style={{ width: 12, height: 12 }} /> : '▶ Run'}
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Event Log */}
        <div className="card" style={{ height: 'fit-content' }}>
          <div className="card-header">
            <span className="card-title">📋 Simulation Log</span>
            <button className="btn btn-ghost btn-sm" onClick={() => setLog([])}>Clear</button>
          </div>
          <div className="sim-log">
            {log.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '40px 0', fontSize: '0.85rem' }}>
                No events yet. Trigger an event to begin.
              </div>
            ) : log.map(entry => (
              <div key={entry.id} className={`sim-log-entry sim-log-${entry.type}`}>
                <span className="sim-log-ts">{entry.ts}</span>
                <span className="sim-log-msg">{entry.msg}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
