import { useEffect, useMemo, useState } from 'react'
import { buildings as buildingApi, incidents as incidentApi, occupancy as occupancyApi, routing, sensors as sensorApi } from '../services/api'
import './BuildingMap.css'

const FLOOR_ORDER = [2, 1, 0]
const COLORS = {
  SAFE: { fill: '#e9f3ed', stroke: '#27754e', ink: '#246343' },
  CAUTION: { fill: '#fbf1db', stroke: '#ad7619', ink: '#84590f' },
  DANGER: { fill: '#fbe4e0', stroke: '#c53d35', ink: '#a72e28' },
  BLOCKED: { fill: '#e6e8e5', stroke: '#59635e', ink: '#424b46' },
  EVACUATING: { fill: '#e4f1ee', stroke: '#176f64', ink: '#155c53' },
  CLEARED: { fill: '#e9eef7', stroke: '#5578a9', ink: '#42648f' },
}

const TYPE_LABEL = {
  ROOM: 'OCCUPIED ZONE', CORRIDOR: 'CONNECTOR', JUNCTION: 'ROUTE JUNCTION',
  STAIRCASE: 'STAIR CORE', EXIT: 'BUILDING EXIT', ASSEMBLY_POINT: 'ASSEMBLY AREA', DOOR: 'ACCESS POINT',
}

const MAP_WIDTH = 1200
const MAP_HEIGHT = 500

// Each floor uses the same fixed scale and roomy lane spacing. Small screens
// scroll the plan horizontally instead of shrinking rooms into one another.
const FLOOR_LAYOUT = {
  n_201: { x: 160, y: 72 }, n_203: { x: 160, y: 168 }, n_202: { x: 160, y: 264 }, n_lab204: { x: 160, y: 360 }, n_205: { x: 160, y: 448 },
  n_corrA: { x: 390, y: 72 }, n_corrC_f2: { x: 390, y: 168 }, n_corrB: { x: 390, y: 264 },
  n_junc_f2: { x: 620, y: 120 }, n_juncC_f2: { x: 620, y: 384 },
  n_stairA_f2: { x: 850, y: 120 }, n_stairB_f2: { x: 850, y: 336 },
  n_stairC_f2: { x: 850, y: 424 },

  n_101: { x: 160, y: 136 }, n_102: { x: 160, y: 360 },
  n_corrA_f1: { x: 390, y: 136 }, n_corrB_f1: { x: 390, y: 360 }, n_juncC_f1: { x: 620, y: 248 },
  n_stairA_f1: { x: 850, y: 136 }, n_stairB_f1: { x: 850, y: 360 },
  n_stairC_f1: { x: 850, y: 424 },

  n_001: { x: 160, y: 136 }, n_002: { x: 160, y: 360 },
  n_corrA_gf: { x: 390, y: 136 }, n_corrB_gf: { x: 390, y: 360 }, n_juncC_gf: { x: 620, y: 248 },
  n_stairA_gf: { x: 620, y: 72 }, n_stairB_gf: { x: 620, y: 432 },
  n_exitA: { x: 850, y: 72 }, n_exitB: { x: 850, y: 432 },
  n_stairC_gf: { x: 620, y: 300 }, n_exitC: { x: 850, y: 300 }, n_assemblyC: { x: 1080, y: 300 },
  n_assemblyA: { x: 1080, y: 72 }, n_assemblyB: { x: 1080, y: 432 },
}

function nodeSize(type) {
  if (type === 'CORRIDOR') return { w: 176, h: 56 }
  if (type === 'JUNCTION') return { w: 142, h: 66 }
  if (type === 'STAIRCASE') return { w: 154, h: 76 }
  if (type === 'EXIT') return { w: 166, h: 72 }
  if (type === 'ASSEMBLY_POINT') return { w: 188, h: 76 }
  return { w: 182, h: 78 }
}

function nodeCenter(node) {
  return FLOOR_LAYOUT[node.node_id] || { x: 130, y: 310 }
}

function connectionPath(edge, nodesById) {
  const from = nodesById[edge.from_node]
  const to = nodesById[edge.to_node]
  if (!from || !to) return null
  const a = nodeCenter(from)
  const b = nodeCenter(to)
  const aSize = nodeSize(from.type)
  const bSize = nodeSize(to.type)
  const startX = a.x + (b.x >= a.x ? aSize.w / 2 : -aSize.w / 2)
  const endX = b.x + (a.x >= b.x ? bSize.w / 2 : -bSize.w / 2)
  if (Math.abs(a.y - b.y) < 6) return { d: `M ${startX} ${a.y} H ${endX}`, mid: { x: (startX + endX) / 2, y: a.y } }
  const elbow = (startX + endX) / 2
  return {
    d: `M ${startX} ${a.y} H ${elbow} V ${b.y} H ${endX}`,
    mid: { x: elbow, y: (a.y + b.y) / 2 },
  }
}

function edgeIsBlocked(edge) {
  return Boolean(edge.state?.blocked || edge.state?.passable === false)
}

function floorLabel(floor) {
  return floor === 0 ? 'GROUND FLOOR' : `FLOOR ${floor}`
}

export default function BuildingMapPage({ buildingState, buildingId, incidents = [], onBuildingStateChange, onIncidentsChange }) {
  const [selectedNodeId, setSelectedNodeId] = useState('n_lab204')
  const [selectedEdgeId, setSelectedEdgeId] = useState('e_junc_stairA_f2')
  const [startNode, setStartNode] = useState('n_lab204')
  const [incidentType, setIncidentType] = useState('FIRE')
  const [originNode, setOriginNode] = useState('n_lab204')
  const [severity, setSeverity] = useState('HIGH')
  const [activeIncidentId, setActiveIncidentId] = useState('')
  const [route, setRoute] = useState(null)
  const [routeLoading, setRouteLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const [notice, setNotice] = useState(null)
  const [occupancySummary, setOccupancySummary] = useState(null)

  const nodes = buildingState?.nodes || []
  const edges = buildingState?.edges || []
  const nodesById = useMemo(() => Object.fromEntries(nodes.map(node => [node.node_id, node])), [nodes])
  const selectedNode = nodesById[selectedNodeId]
  const activeIncidents = incidents.filter(item => ['ACTIVE', 'CONFIRMED'].includes(item.state))
  const selectedEdge = edges.find(edge => edge.edge_id === selectedEdgeId)
  const routeNodeIds = new Set(route?.path_nodes || [])
  const routeEdgeIds = new Set((route?.path_nodes || []).slice(1).map((nodeId, index) => {
    const previousId = route.path_nodes[index]
    const edge = edges.find(item =>
      (item.from_node === previousId && item.to_node === nodeId) ||
      (item.bidirectional && item.from_node === nodeId && item.to_node === previousId)
    )
    return edge?.edge_id
  }).filter(Boolean))
  const brokenCount = edges.filter(edgeIsBlocked).length
  const openCount = edges.length - brokenCount
  const roomPresenceByNode = useMemo(() => Object.fromEntries((occupancySummary?.rooms || []).map(room => [room.node_id, room])), [occupancySummary])

  useEffect(() => {
    let current = true
    const refreshPresence = () => occupancyApi.summary(buildingId).then(data => { if (current) setOccupancySummary(data) }).catch(() => {})
    refreshPresence()
    const timer = setInterval(refreshPresence, 5000)
    return () => { current = false; clearInterval(timer) }
  }, [buildingId])

  useEffect(() => {
    let current = true
    Promise.all([buildingApi.state(buildingId), incidentApi.list(buildingId)])
      .then(([freshState, freshIncidents]) => {
        if (!current) return
        onBuildingStateChange?.(freshState)
        onIncidentsChange?.(freshIncidents)
      })
      .catch(error => setNotice({ type: 'error', text: `Building state could not be refreshed: ${error.message}` }))
    return () => { current = false }
  }, [buildingId, onBuildingStateChange, onIncidentsChange])

  useEffect(() => {
    if (activeIncidentId || !activeIncidents.length) return
    setActiveIncidentId(activeIncidents[0].id)
  }, [activeIncidents, activeIncidentId])

  useEffect(() => {
    if (!nodes.length) return
    let current = true
    setRouteLoading(true)
    routing.evacuate(buildingId, startNode)
      .then(data => { if (current) setRoute(data) })
      .catch(error => { if (current) setRoute({ error: error.message, path_nodes: [] }) })
      .finally(() => { if (current) setRouteLoading(false) })
    return () => { current = false }
  }, [buildingId, startNode, buildingState])

  const triggerIncident = async (event) => {
    event.preventDefault()
    setActionLoading(true)
    setNotice(null)
    try {
      const result = await sensorApi.simulate({
        building_id: buildingId,
        incident_type: incidentType,
        origin_node: originNode,
        severity,
        auto_confirm: true,
        description: `Live demo: ${incidentType.replace(/_/g, ' ')} at ${nodesById[originNode]?.label || originNode}`,
      })
      setActiveIncidentId(result.incident_id)
      const [freshState, freshIncidents] = await Promise.all([buildingApi.state(buildingId), incidentApi.list(buildingId)])
      onBuildingStateChange?.(freshState)
      onIncidentsChange?.(freshIncidents)
      setSelectedNodeId(originNode)
      setNotice({ type: 'success', text: `${incidentType.replace(/_/g, ' ')} raised at ${nodesById[originNode]?.label || originNode}. The digital twin is updating live.` })
    } catch (error) {
      setNotice({ type: 'error', text: `Incident could not be raised: ${error.message}` })
    } finally {
      setActionLoading(false)
    }
  }

  const breakSelectedConnection = async () => {
    if (!activeIncidentId || !selectedEdge) return
    setActionLoading(true)
    setNotice(null)
    try {
      await incidentApi.blockPath(activeIncidentId, null, selectedEdge.edge_id)
      const [freshState, freshIncidents] = await Promise.all([buildingApi.state(buildingId), incidentApi.list(buildingId)])
      onBuildingStateChange?.(freshState)
      onIncidentsChange?.(freshIncidents)
      setNotice({ type: 'success', text: `${nodesById[selectedEdge.from_node]?.label} ↔ ${nodesById[selectedEdge.to_node]?.label} is now impassable. Recalculating the safest route…` })
    } catch (error) {
      setNotice({ type: 'error', text: `Connection could not be blocked: ${error.message}` })
    } finally {
      setActionLoading(false)
    }
  }

  const chooseRouteStart = (event) => setStartNode(event.target.value)

  return (
    <div className="page building-map-page">
      <div className="map-intro">
        <div>
          <span className="map-kicker">DIGITAL TWIN · LIVE STATE</span>
          <h1>Engineering Block A</h1>
          <p>Three connected levels. Every room, route and stair core updates as building conditions change.</p>
        </div>
        <div className={`map-live-status ${buildingState?.overall_status === 'SAFE' ? 'is-safe' : 'is-alert'}`}>
          <span className="live-status-mark" />
          <span>{buildingState?.overall_status || 'SYNCING'}</span>
          <small>Building status</small>
        </div>
      </div>

      <div className="map-summary-strip">
        <div><strong>{nodes.length}</strong><span>mapped zones</span></div>
        <div><strong>{openCount}</strong><span>open connections</span></div>
        <div className={brokenCount ? 'summary-alert' : ''}><strong>{brokenCount}</strong><span>blocked connections</span></div>
        <div><strong>{activeIncidents.length}</strong><span>active incidents</span></div>
        <div><strong>{occupancySummary?.estimated_people ?? '—'}</strong><span>estimated people</span></div>
        <div><strong>{occupancySummary?.registered_occupants ?? '—'}</strong><span>occupant accounts</span></div>
        <div><strong>{occupancySummary?.connected_users ?? '—'}</strong><span>logged in now</span></div>
        <div className={occupancySummary?.safe_occupants ? 'people-safe-summary' : ''}><strong>{occupancySummary?.active_incident_id ? occupancySummary.safe_occupants : '—'}</strong><span>safe confirmations</span></div>
        <div className="map-sync"><span className="conn-dot connected" /> Live digital twin</div>
      </div>

      <div className="demo-tools-grid">
        <section className="card demo-control-card">
          <div className="demo-card-heading">
            <div className="demo-step-number">01</div>
            <div><span className="demo-eyebrow">CREATE A LIVE EVENT</span><h2>Raise an incident</h2></div>
          </div>
          <form onSubmit={triggerIncident}>
            <div className="demo-form-grid">
              <label className="form-group"><span className="form-label">Incident type</span>
                <select className="form-select" value={incidentType} onChange={event => setIncidentType(event.target.value)}>
                  {['FIRE', 'SMOKE', 'GAS_LEAK', 'FLOODING', 'ELECTRICAL_HAZARD'].map(type => <option key={type} value={type}>{type.replace(/_/g, ' ')}</option>)}
                </select>
              </label>
              <label className="form-group"><span className="form-label">Location</span>
                <select className="form-select" value={originNode} onChange={event => setOriginNode(event.target.value)}>
                  {nodes.filter(node => ['ROOM', 'CORRIDOR', 'JUNCTION'].includes(node.type)).map(node => <option key={node.node_id} value={node.node_id}>{node.label} · {floorLabel(node.floor)}</option>)}
                </select>
              </label>
              <label className="form-group"><span className="form-label">Severity</span>
                <select className="form-select" value={severity} onChange={event => setSeverity(event.target.value)}>
                  {['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'].map(level => <option key={level}>{level}</option>)}
                </select>
              </label>
            </div>
            <button className="btn btn-danger demo-action-button" disabled={actionLoading || !nodes.length}>
              {actionLoading ? 'Updating building…' : `Raise ${incidentType.replace(/_/g, ' ').toLowerCase()} alert`}
            </button>
          </form>
          <p className="demo-helper">Demo events are auto-confirmed so the map changes immediately. Use the Incidents page to show the verification workflow.</p>
        </section>

        <section className="card demo-control-card reroute-control-card">
          <div className="demo-card-heading">
            <div className="demo-step-number">02</div>
            <div><span className="demo-eyebrow">TRIGGER A ROUTE CHANGE</span><h2>Close a connection</h2></div>
          </div>
          <label className="form-group"><span className="form-label">Connection to close</span>
            <select className="form-select" value={selectedEdgeId} onChange={event => setSelectedEdgeId(event.target.value)}>
              {edges.map(edge => <option key={edge.edge_id} value={edge.edge_id}>{nodesById[edge.from_node]?.label} ↔ {nodesById[edge.to_node]?.label}{edgeIsBlocked(edge) ? ' · ALREADY BLOCKED' : ''}</option>)}
            </select>
          </label>
          <button className="btn btn-primary demo-action-button" onClick={breakSelectedConnection} disabled={actionLoading || !activeIncidentId || !selectedEdge || edgeIsBlocked(selectedEdge)}>
            {actionLoading ? 'Updating route…' : selectedEdge && edgeIsBlocked(selectedEdge) ? 'Connection already blocked' : 'Mark connection impassable'}
          </button>
          <p className="demo-helper">First raise an incident. Then close a link used by the current route to show the reroute.</p>
        </section>
      </div>

      {notice && <div className={`map-notice ${notice.type}`} role="status">{notice.text}</div>}

      <section className="card route-overview-card">
        <div className="route-overview-main">
          <div className="route-overview-icon">↗</div>
          <div className="route-overview-copy">
            <span className="demo-eyebrow">SAFE EVACUATION ROUTE</span>
            <h2>{routeLoading ? 'Recalculating route…' : route?.target_label ? `Route to ${route.target_label}` : route?.error ? 'No safe route available' : 'Waiting for building map'}</h2>
            <p>{route?.path_nodes?.length ? route.path_nodes.map(id => nodesById[id]?.label || id).join('  →  ') : route?.error || 'Select an origin zone to preview its safest exit.'}</p>
          </div>
        </div>
        <div className="route-start-select">
          <label htmlFor="route-start" className="form-label">Evacuation starts at</label>
          <select id="route-start" className="form-select" value={startNode} onChange={chooseRouteStart}>
            {nodes.filter(node => ['ROOM', 'CORRIDOR', 'JUNCTION'].includes(node.type)).map(node => <option key={node.node_id} value={node.node_id}>{node.label}</option>)}
          </select>
        </div>
        <div className="route-metrics">
          <div><strong>{route?.total_distance_m != null ? `${Math.round(route.total_distance_m)} m` : '—'}</strong><span>distance</span></div>
          <div><strong>{route?.total_time_min != null ? `${route.total_time_min} min` : '—'}</strong><span>estimated walk</span></div>
          <div><strong>{route?.safety_score != null ? `${Math.round(route.safety_score * 100)}%` : '—'}</strong><span>route safety</span></div>
        </div>
      </section>

      <div className="map-section-heading">
        <div><span className="demo-eyebrow">ALL LEVELS · SHARED STAIR CORES</span><h2>Building overview</h2></div>
        <div className="map-legend">
          <span><i className="legend-swatch safe" />Safe</span>
          <span><i className="legend-swatch caution" />Caution</span>
          <span><i className="legend-swatch danger" />Hazard</span>
          <span><i className="legend-link" />Open link</span>
          <span><i className="legend-link broken" />Broken link</span>
          <span><i className="legend-route" />Recommended route</span>
        </div>
      </div>

      <div className="floor-stack">
        {FLOOR_ORDER.map(floor => (
          <FloorPanel
            key={floor}
            floor={floor}
            nodes={nodes.filter(node => node.floor === floor)}
            edges={edges.filter(edge => !edge.floor_change && nodesById[edge.from_node]?.floor === floor && nodesById[edge.to_node]?.floor === floor)}
            nodesById={nodesById}
            routeNodeIds={routeNodeIds}
            routeEdgeIds={routeEdgeIds}
            selectedNodeId={selectedNodeId}
            selectedEdgeId={selectedEdgeId}
            roomPresenceByNode={roomPresenceByNode}
            onSelectNode={setSelectedNodeId}
            onSelectEdge={setSelectedEdgeId}
            selectedNode={selectedNode}
          />
        ))}
      </div>

      <section className="interfloor-section">
        <div className="interfloor-heading"><span className="demo-eyebrow">VERTICAL MOVEMENT</span><h2>Stair cores connect the floors</h2></div>
        <div className="interfloor-grid">
          {edges.filter(edge => edge.floor_change).map(edge => (
            <button key={edge.edge_id} className={`interfloor-link ${edgeIsBlocked(edge) ? 'is-broken' : ''} ${selectedEdgeId === edge.edge_id ? 'is-selected' : ''}`} onClick={() => setSelectedEdgeId(edge.edge_id)}>
              <span className="stair-glyph">▤</span>
              <span><strong>{nodesById[edge.from_node]?.label} <b>↓</b> {nodesById[edge.to_node]?.label}</strong><small>{edgeIsBlocked(edge) ? 'CONNECTION BROKEN' : 'STAIR CONNECTION OPEN'}</small></span>
              <span className="interfloor-state">{edgeIsBlocked(edge) ? '×' : '↕'}</span>
            </button>
          ))}
        </div>
      </section>

      <div className="map-detail-strip">
        <div className="map-detail-block">
          <span className="demo-eyebrow">SELECTED ZONE</span>
          {selectedNode ? <>
            <strong>{selectedNode.label}</strong>
            <span>{floorLabel(selectedNode.floor)} · {TYPE_LABEL[selectedNode.type] || selectedNode.type}</span>
            <span className={`zone-state-text status-${(selectedNode.state?.status || 'SAFE').toLowerCase()}`}>{selectedNode.state?.status || 'SAFE'}{selectedNode.state?.hazard_type ? ` · ${selectedNode.state.hazard_type.replace(/_/g, ' ')}` : ''}</span>
            {selectedNode.sensors?.length > 0 && <span>{selectedNode.sensors.length} connected sensors</span>}
          </> : <span>Select any room, connector or stair core to inspect it.</span>}
        </div>
        <div className="map-detail-block selected-connection-detail">
          <span className="demo-eyebrow">SELECTED CONNECTION</span>
          {selectedEdge ? <>
            <strong>{nodesById[selectedEdge.from_node]?.label} ↔ {nodesById[selectedEdge.to_node]?.label}</strong>
            <span>{selectedEdge.distance_m} m · {Math.round(selectedEdge.traversal_time_s)} sec · {selectedEdge.type.replace(/_/g, ' ')}</span>
            <span className={edgeIsBlocked(selectedEdge) ? 'connection-state broken-text' : 'connection-state'}>{edgeIsBlocked(selectedEdge) ? 'LINK BROKEN · excluded from routing' : 'LINK OPEN · available to routing'}</span>
          </> : <span>Select a corridor connection on the map.</span>}
        </div>
      </div>

      {activeIncidents.length > 0 && (
        <div className="map-active-incident"><span className="incident-pulse-mark" /><span><strong>Active incident</strong> {activeIncidents[0].type.replace(/_/g, ' ')} at {nodesById[activeIncidents[0].origin_node]?.label || activeIncidents[0].origin_node}</span><span className="badge badge-danger">{activeIncidents[0].severity}</span></div>
      )}
    </div>
  )
}

function FloorPanel({ floor, nodes, edges, nodesById, routeNodeIds, routeEdgeIds, selectedNodeId, selectedEdgeId, onSelectNode, onSelectEdge, selectedNode, roomPresenceByNode }) {
  const edgeData = edges.map(edge => ({ edge, shape: connectionPath(edge, nodesById) })).filter(entry => entry.shape)
  const edgeStyle = (edge) => {
    if (edgeIsBlocked(edge)) return { stroke: '#c53d35', dash: '12 10', state: 'broken' }
    if (routeEdgeIds.has(edge.edge_id)) return { stroke: '#168267', dash: '', state: 'route' }
    if ((edge.state?.hazard_level || 0) >= 0.15) return { stroke: '#ad7619', dash: '7 7', state: 'caution' }
    return { stroke: '#66736d', dash: '', state: 'open' }
  }

  return (
    <section className={`floor-panel ${selectedNode && selectedNode.floor === floor ? 'has-selected-zone' : ''}`}>
      <div className="floor-panel-heading">
        <div className="floor-index">{floor === 0 ? '00' : `0${floor}`}</div>
        <div><h3>{floorLabel(floor)}</h3><span>{nodes.length} mapped zones · {edges.length} corridor links</span></div>
        <div className="floor-mini-state"><span className="live-status-mark" /> Live state</div>
      </div>
      <div className="floor-map-scroll" aria-label={`${floorLabel(floor)} map; scroll horizontally to inspect all zones`}>
      <div className="floor-plan-canvas">
        <svg className="floor-connectors" viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} preserveAspectRatio="none" aria-label={`${floorLabel(floor)} corridor connections`}>
          <defs>
            <filter id={`route-glow-${floor}`} x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="5" result="blur" /><feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          </defs>
          {edgeData.map(({ edge, shape }) => {
            const style = edgeStyle(edge)
            const selected = edge.edge_id === selectedEdgeId
            const selectedBroken = edgeIsBlocked(edge)
            const { x, y } = shape.mid
            return (
              <g key={edge.edge_id} className={`map-edge edge-${style.state} ${selected ? 'edge-selected' : ''}`} onClick={() => onSelectEdge(edge.edge_id)} role="button" tabIndex="0" aria-label={`${nodesById[edge.from_node]?.label} to ${nodesById[edge.to_node]?.label}, ${selectedBroken ? 'broken' : 'open'}`}>
                <path d={shape.d} className="edge-hit-area" />
                <path d={shape.d} className="edge-channel" />
                <path d={shape.d} className="edge-signal" stroke={style.stroke} strokeDasharray={style.dash} filter={style.state === 'route' ? `url(#route-glow-${floor})` : undefined} />
                {selectedBroken ? <g className="edge-break-mark" transform={`translate(${x} ${y})`}>
                  <rect x="-21" y="-18" width="42" height="36" rx="8" />
                  <path d="M-8 -8 L8 8 M8 -8 L-8 8" />
                  <text y="34" textAnchor="middle">LINK CUT</text>
                </g> : selected ? <g className="edge-open-mark" transform={`translate(${x} ${y})`}>
                  <rect x="-21" y="-14" width="42" height="28" rx="8" />
                  <path d="M-8 0 L-2 6 L9 -7" />
                </g> : null}
              </g>
            )
          })}
        </svg>
        {nodes.map(node => <ZoneCard key={node.node_id} node={node} selected={node.node_id === selectedNodeId} onSelect={() => onSelectNode(node.node_id)} route={routeNodeIds.has(node.node_id)} presence={roomPresenceByNode[node.node_id]} />)}
        {nodes.length === 0 && <div className="floor-no-data">No zones are mapped on this floor.</div>}
      </div>
      </div>
    </section>
  )
}

function ZoneCard({ node, selected, onSelect, route, presence }) {
  const position = nodeCenter(node)
  const size = nodeSize(node.type)
  const status = node.state?.status || 'SAFE'
  const palette = COLORS[status] || COLORS.SAFE
  const hazard = status === 'DANGER' || status === 'BLOCKED'
  const occupancy = node.current_occupancy || 0
  return (
    <button
      className={`zone-card type-${node.type.toLowerCase()} status-${status.toLowerCase()} ${selected ? 'is-selected' : ''} ${route ? 'is-on-route' : ''}`}
      style={{ left: `${position.x / MAP_WIDTH * 100}%`, top: `${position.y / MAP_HEIGHT * 100}%`, width: `${size.w / MAP_WIDTH * 100}%`, minHeight: `${size.h}px`, '--zone-fill': palette.fill, '--zone-stroke': palette.stroke, '--zone-ink': palette.ink }}
      onClick={onSelect}
      title={`${node.label} · ${status}${presence ? ` · ${occupancy} estimated · ${presence.registered_occupants} registered · ${presence.connected_occupants} online` : ''}`}
    >
      <span className="zone-card-accent" />
      <span className="zone-card-type">{TYPE_LABEL[node.type] || node.type}</span>
      <strong>{node.label}</strong>
      <span className="zone-card-meta">
        {hazard ? <><i className="hazard-marker" />{node.state?.hazard_type?.replace(/_/g, ' ') || status}</> : node.type === 'STAIRCASE' ? 'UP / DOWN' : `${occupancy} / ${node.capacity || '—'} occupants`}
      </span>
      {node.type === 'ROOM' && presence && <span className="zone-card-presence">{presence.registered_occupants} registered · {presence.connected_occupants} online</span>}
      {route && <span className="route-tag">SAFE ROUTE</span>}
    </button>
  )
}
