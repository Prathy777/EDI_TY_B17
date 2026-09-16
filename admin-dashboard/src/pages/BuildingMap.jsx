import { useState, useEffect } from 'react'
import { incidents as incidentApi, sensors as sensorApi } from '../services/api'

const STATUS_COLOR = {
  SAFE: '#10b981', CAUTION: '#f59e0b', DANGER: '#ef4444',
  BLOCKED: '#374151', EVACUATING: '#f97316', CLEARED: '#6366f1',
}
const NODE_RADIUS = { ROOM: 18, CORRIDOR: 12, JUNCTION: 10, STAIRCASE: 15, EXIT: 20, ASSEMBLY_POINT: 22, DOOR: 8 }

export default function BuildingMapPage({ buildingState, buildingId }) {
  const [selectedNode, setSelectedNode] = useState(null)
  const [hoveredNode, setHoveredNode] = useState(null)
  const [floor, setFloor] = useState(2)

  const nodes = buildingState?.nodes || []
  const edges = buildingState?.edges || []
  const floors = [...new Set(nodes.map(n => n.floor))].sort((a, b) => b - a)

  const visibleNodes = nodes.filter(n => n.floor === floor)
  const visibleNodeIds = new Set(visibleNodes.map(n => n.node_id))

  // Only show edges where both endpoints are on the current floor (or it's a staircase connecting floors shown on this floor's side)
  const visibleEdges = edges.filter(e =>
    visibleNodeIds.has(e.from_node) && visibleNodeIds.has(e.to_node)
  )

  const getNodeById = (id) => nodes.find(n => n.node_id === id)

  const scaleX = (x) => x * 1.2 + 20
  const scaleY = (y) => y * 1.0 + 20

  return (
    <div className="page">
      <div style={{ display: 'flex', gap: 20 }}>
        {/* Map */}
        <div className="card" style={{ flex: 1 }}>
          <div className="card-header">
            <span className="card-title">🏢 Building Graph — Floor {floor}</span>
            <div style={{ display: 'flex', gap: 8 }}>
              {floors.map(f => (
                <button
                  key={f}
                  className={`btn btn-sm ${floor === f ? 'btn-primary' : 'btn-ghost'}`}
                  onClick={() => setFloor(f)}
                >
                  {f === 0 ? 'GF' : `F${f}`}
                </button>
              ))}
            </div>
          </div>

          {/* Legend */}
          <div style={{ display: 'flex', gap: 16, marginBottom: 16, flexWrap: 'wrap' }}>
            {Object.entries(STATUS_COLOR).map(([status, color]) => (
              <div key={status} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                <div style={{ width: 10, height: 10, borderRadius: '50%', background: color }} />
                <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{status}</span>
              </div>
            ))}
          </div>

          <div style={{ overflowX: 'auto' }}>
            <svg width="800" height="400" style={{ background: 'rgba(0,0,0,0.2)', borderRadius: 12, display: 'block' }}>
              {/* Edges */}
              {visibleEdges.map(e => {
                const from = getNodeById(e.from_node)
                const to = getNodeById(e.to_node)
                if (!from || !to) return null
                const blocked = e.state?.blocked
                const hazard = e.state?.hazard_level || 0
                const stroke = blocked ? '#ef4444' : hazard > 0.5 ? '#f59e0b' : '#334155'
                const dash = blocked ? '6,4' : e.type === 'DOOR' ? '3,3' : undefined
                return (
                  <g key={e.edge_id}>
                    <line
                      x1={scaleX(from.position.x)} y1={scaleY(from.position.y)}
                      x2={scaleX(to.position.x)} y2={scaleY(to.position.y)}
                      stroke={stroke}
                      strokeWidth={blocked ? 2 : 1.5}
                      strokeDasharray={dash}
                      opacity={0.7}
                    />
                    {blocked && (
                      <text
                        x={(scaleX(from.position.x) + scaleX(to.position.x)) / 2}
                        y={(scaleY(from.position.y) + scaleY(to.position.y)) / 2 - 5}
                        fill="#ef4444" fontSize="10" textAnchor="middle"
                      >🚧</text>
                    )}
                  </g>
                )
              })}

              {/* Nodes */}
              {visibleNodes.map(n => {
                const cx = scaleX(n.position.x)
                const cy = scaleY(n.position.y)
                const r = NODE_RADIUS[n.type] || 14
                const color = STATUS_COLOR[n.state?.status] || '#334155'
                const isSelected = selectedNode?.node_id === n.node_id
                const isHovered = hoveredNode === n.node_id
                return (
                  <g
                    key={n.node_id}
                    style={{ cursor: 'pointer' }}
                    onClick={() => setSelectedNode(n)}
                    onMouseEnter={() => setHoveredNode(n.node_id)}
                    onMouseLeave={() => setHoveredNode(null)}
                  >
                    {/* Glow ring for danger */}
                    {n.state?.status === 'DANGER' && (
                      <circle cx={cx} cy={cy} r={r + 8} fill="rgba(239,68,68,0.15)" />
                    )}
                    {/* Selection ring */}
                    {isSelected && (
                      <circle cx={cx} cy={cy} r={r + 5} fill="none" stroke="#3b82f6" strokeWidth={2} />
                    )}
                    <circle
                      cx={cx} cy={cy} r={r}
                      fill={color}
                      opacity={isHovered ? 1 : 0.85}
                      stroke={isSelected ? '#3b82f6' : 'rgba(0,0,0,0.3)'}
                      strokeWidth={isSelected ? 2 : 1}
                    />
                    {/* Hazard icon */}
                    {n.state?.status === 'DANGER' && (
                      <text cx={cx} cy={cy} x={cx} y={cy + 1} textAnchor="middle" dominantBaseline="middle" fontSize="10">🔥</text>
                    )}
                    {n.state?.status === 'BLOCKED' && (
                      <text x={cx} y={cy + 1} textAnchor="middle" dominantBaseline="middle" fontSize="10">🚧</text>
                    )}
                    {n.type === 'EXIT' && n.state?.status !== 'BLOCKED' && (
                      <text x={cx} y={cy + 1} textAnchor="middle" dominantBaseline="middle" fontSize="10">🚪</text>
                    )}
                    {n.type === 'ASSEMBLY_POINT' && (
                      <text x={cx} y={cy + 1} textAnchor="middle" dominantBaseline="middle" fontSize="10">🏁</text>
                    )}
                    {/* Label */}
                    <text
                      x={cx} y={cy + r + 11}
                      textAnchor="middle"
                      fill="rgba(255,255,255,0.8)"
                      fontSize="9"
                      fontFamily="Inter, sans-serif"
                    >
                      {n.label.length > 14 ? n.label.slice(0, 13) + '…' : n.label}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
        </div>

        {/* Node Detail Panel */}
        <div style={{ width: 280 }}>
          <div className="card" style={{ height: '100%' }}>
            <div className="card-title" style={{ marginBottom: 16 }}>Node Details</div>
            {selectedNode ? (
              <NodeDetail node={selectedNode} />
            ) : (
              <div style={{ color: 'var(--text-muted)', fontSize: '0.82rem', textAlign: 'center', marginTop: 40 }}>
                Click a node to inspect its state
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function NodeDetail({ node: n }) {
  const color = STATUS_COLOR[n.state?.status] || '#334155'
  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
        <div style={{ width: 14, height: 14, borderRadius: '50%', background: color, flexShrink: 0 }} />
        <div>
          <div style={{ fontWeight: 700, color: 'var(--text-primary)' }}>{n.label}</div>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Floor {n.floor} · {n.type}</div>
        </div>
      </div>
      <hr className="divider" />
      <InfoRow label="Status" value={<span style={{ color }}>{n.state?.status}</span>} />
      {n.state?.hazard_type && <InfoRow label="Hazard" value={n.state.hazard_type} />}
      <InfoRow label="Hazard Level" value={
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div style={{ flex: 1, height: 4, background: 'var(--bg-secondary)', borderRadius: 2 }}>
            <div style={{ width: `${Math.round((n.state?.hazard_level || 0) * 100)}%`, height: '100%', background: color, borderRadius: 2 }} />
          </div>
          <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{Math.round((n.state?.hazard_level || 0) * 100)}%</span>
        </div>
      } />
      <InfoRow label="Blocked" value={n.state?.blocked ? '🚧 Yes' : '✓ No'} />
      <InfoRow label="Capacity" value={n.capacity} />
      {n.sensors?.length > 0 && (
        <>
          <hr className="divider" />
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: 6 }}>SENSORS</div>
          {n.sensors.map(s => (
            <div key={s} style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', padding: '3px 0' }}>📡 {s}</div>
          ))}
        </>
      )}
      {n.state?.last_updated && (
        <>
          <hr className="divider" />
          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
            Updated: {new Date(n.state.last_updated).toLocaleTimeString()}
          </div>
        </>
      )}
    </div>
  )
}

function InfoRow({ label, value }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 0', fontSize: '0.82rem' }}>
      <span style={{ color: 'var(--text-muted)' }}>{label}</span>
      <span style={{ color: 'var(--text-secondary)', fontWeight: 500 }}>{value}</span>
    </div>
  )
}
