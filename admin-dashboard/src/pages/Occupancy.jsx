import { useCallback, useEffect, useState } from 'react'
import { occupancy as occupancyApi, routing } from '../services/api'
import './Occupancy.css'

export default function OccupancyPage({ buildingId, buildingState, incidents, wsEvents = [] }) {
  const [summary, setSummary] = useState(null)
  const [allocation, setAllocation] = useState(null)
  const [drafts, setDrafts] = useState({})
  const [linkDrafts, setLinkDrafts] = useState({})
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const activeIncident = incidents.find(item => ['ACTIVE', 'CONFIRMED'].includes(item.state))
  const refresh = useCallback(async () => {
    try {
      const data = await occupancyApi.summary(buildingId)
      setSummary(data)
      setNotice('')
      setDrafts(Object.fromEntries(data.rooms.map(room => [room.node_id, { maximum_capacity: room.maximum_capacity, current_occupancy: room.current_occupancy, source: room.source }])))
      if (activeIncident) setAllocation(await routing.allocation(activeIncident.id))
      else setAllocation(null)
    } catch (error) { setNotice(error.message) }
  }, [buildingId, activeIncident?.id])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => {
    const timer = setInterval(refresh, 10000)
    return () => clearInterval(timer)
  }, [refresh])
  useEffect(() => {
    if (wsEvents.some(event => ['EVACUATION_ALLOCATION', 'EVACUATION_ALLOCATION_UPDATED', 'EVACUATION_STATUS_UPDATED', 'ROOM_OCCUPANCY_UPDATED', 'LINK_CAPACITY_UPDATED'].includes(event.type))) refresh()
  }, [wsEvents, refresh])

  const saveRoom = async (nodeId) => {
    const data = drafts[nodeId]
    setBusy(true)
    try { await occupancyApi.updateRoom(buildingId, nodeId, { ...data, maximum_capacity: Number(data.maximum_capacity), current_occupancy: Number(data.current_occupancy) }); setNotice('Room occupancy saved.'); await refresh() }
    catch (error) { setNotice(error.message) }
    finally { setBusy(false) }
  }
  const saveLink = async (edgeId) => {
    const data = linkDrafts[edgeId]
    setBusy(true)
    try { await occupancyApi.updateLink(buildingId, edgeId, { maximum_occupancy: Number(data.maximum_occupancy), throughput_per_minute: Number(data.throughput_per_minute) }); setNotice('Link capacity saved.'); await refresh() }
    catch (error) { setNotice(error.message) }
    finally { setBusy(false) }
  }
  const reallocate = async () => {
    if (!activeIncident) return
    setBusy(true)
    try { await routing.allocate(activeIncident.id); setNotice('Central route allocation completed.'); await refresh() }
    catch (error) { setNotice(error.message) }
    finally { setBusy(false) }
  }

  const rooms = summary?.rooms || []
  const nodes = buildingState?.nodes || []
  const edges = (buildingState?.edges || []).filter(edge => ['CORRIDOR', 'STAIRCASE', 'RAMP', 'WALKWAY', 'DOOR'].includes(edge.type))

  return <main className="page occupancy-page">
    <div className="page-heading"><div><span className="map-kicker">BUILDING LOAD · EVACUATION FLOW</span><h1>Occupancy & Routes</h1><p>Configure room estimates and safe link throughput, then allocate people centrally during an active incident.</p></div></div>
    {notice && <div className="occupancy-notice" role="status">{notice}</div>}
    <div className="stat-grid occupancy-stats">
      <Stat label="Estimated people" value={summary?.estimated_people ?? '—'} caption="Sum of room occupancy estimates" />
      <Stat label="Registered occupants" value={summary?.registered_occupants ?? '—'} caption="Active occupant accounts in this building" />
      <Stat label="Room capacity" value={summary?.maximum_capacity ?? '—'} caption="Configured permitted capacity" />
      <Stat label="Logged in now" value={summary?.connected_users ?? 0} caption="Distinct occupants with live app connections" />
      <Stat label="Allocated / requested" value={allocation ? `${allocation.occupants_assigned} / ${allocation.occupants_requested}` : '—'} caption={allocation?.feasible === false ? 'Capacity shortfall needs attention' : 'Current incident allocation'} />
      <Stat label="People safe" value={summary?.active_incident_id ? summary.safe_occupants : '—'} caption={summary?.active_incident_id ? 'Occupants confirmed safe in active incident' : 'No active incident'} />
      <Stat label="Simulated occupants" value={allocation?.simulated_occupants ?? 0} caption="Included in capacity planning" />
    </div>

    <section className="card occupancy-section">
      <div className="card-header"><span className="card-title">Room population by floor</span><span className="badge badge-info">{rooms.length} rooms</span></div>
      <div className="occupancy-room-grid">{rooms.map(room => {
        const draft = drafts[room.node_id] || room
        return <article className="occupancy-room" key={room.node_id}>
          <div className="occupancy-room-title"><div><strong>{room.room_name}</strong><small>Floor {room.floor}</small><small>{room.registered_occupants || 0} registered · {room.connected_occupants || 0} online</small></div><b>{room.current_occupancy}<i> / {room.maximum_capacity}</i></b></div>
          <div className="occupancy-meter"><span style={{ width: `${Math.min(100, room.occupancy_percent)}%` }} /></div>
          <div className="occupancy-inputs">
            <label>Estimated occupants<input type="number" min="0" max={draft.maximum_capacity} value={draft.current_occupancy} onChange={e => setDrafts(prev => ({ ...prev, [room.node_id]: { ...draft, current_occupancy: e.target.value } }))} /></label>
            <label>Maximum capacity<input type="number" min="1" value={draft.maximum_capacity} onChange={e => setDrafts(prev => ({ ...prev, [room.node_id]: { ...draft, maximum_capacity: e.target.value } }))} /></label>
          </div>
          <div className="occupancy-room-footer"><select value={draft.source} onChange={e => setDrafts(prev => ({ ...prev, [room.node_id]: { ...draft, source: e.target.value } }))}><option value="ADMIN_ESTIMATE">Admin estimate</option><option value="SIMULATION">Simulation</option><option value="SENSOR_ACTIVITY">Sensor activity indicator</option></select><button className="btn btn-primary" disabled={busy} onClick={() => saveRoom(room.node_id)}>Save</button></div>
        </article>
      })}</div>
    </section>

    <section className="card occupancy-section">
      <div className="card-header"><span className="card-title">Corridor and stair throughput</span><span className="occupancy-note">Throughput is people/minute; maximum occupancy is simultaneous planned load.</span></div>
      <div className="capacity-table">{edges.map(edge => {
        const from = nodes.find(node => node.node_id === edge.from_node)?.label || edge.from_node
        const to = nodes.find(node => node.node_id === edge.to_node)?.label || edge.to_node
        const draft = linkDrafts[edge.edge_id] || { maximum_occupancy: edge.capacity ?? 100, throughput_per_minute: edge.throughput_per_minute ?? 12 }
        return <div className="capacity-row" key={edge.edge_id}><div><strong>{from} ↔ {to}</strong><small>{edge.type} · {edge.state?.blocked ? 'Blocked' : 'Available'}</small></div><label>Max occupants<input type="number" min="1" value={draft.maximum_occupancy} onChange={e => setLinkDrafts(prev => ({ ...prev, [edge.edge_id]: { ...draft, maximum_occupancy: e.target.value } }))} /></label><label>People / minute<input type="number" min="0.1" step="0.1" value={draft.throughput_per_minute} onChange={e => setLinkDrafts(prev => ({ ...prev, [edge.edge_id]: { ...draft, throughput_per_minute: e.target.value } }))} /></label><button className="btn btn-secondary" disabled={busy} onClick={() => saveLink(edge.edge_id)}>Save</button></div>
      })}</div>
    </section>

    <section className="card occupancy-section">
      <div className="card-header"><span className="card-title">Active evacuation allocation</span><button className="btn btn-primary" disabled={!activeIncident || busy} onClick={reallocate}>{busy ? 'Working…' : 'Recalculate allocation'}</button></div>
      {!activeIncident ? <p className="occupancy-empty">Confirm an incident to start a shared route allocation.</p> : !allocation?.routes?.length ? <p className="occupancy-empty">No saved route assignment is available yet. Configure room occupancy and recalculate.</p> : <>
        <div className={`allocation-status ${allocation.feasible === false ? 'is-infeasible' : ''}`}>{allocation.feasible === false ? `Capacity shortfall: ${Object.values(allocation.unassigned_by_origin || {}).reduce((sum, count) => sum + count, 0)} people have no feasible assignment.` : `All ${allocation.occupants_assigned} modeled occupants have a safe route.`} · Version {allocation.assignment_version} · {allocation.registered_users_evacuating ?? allocation.registered_users_assigned ?? 0} registered still evacuating</div>
        <div className="allocation-route-grid">{allocation.routes.map(route => <article className="allocation-route" key={route.exit_node}><span>ROUTE TO</span><h3>{route.exit_label}</h3><p>Via {route.path_nodes.map(id => nodes.find(node => node.node_id === id)?.label || id).join(' → ')}</p><div className="allocation-route-count"><b>{route.occupants}<small> assigned</small></b><span>{route.capacity_occupants ?? '—'} modeled places</span></div><small>Flow limit {route.throughput_per_minute} people/min · {Math.round(route.travel_time_s)}s travel</small></article>)}</div>
        <div className="assignment-list">{allocation.assignments.map(person => <div key={person.user_id}><strong>{person.name}</strong><span>{person.start_node} → {person.exit_node}</span><em>{person.status}</em></div>)}</div>
      </>}
    </section>
    <p className="occupancy-disclaimer">Estimated occupancy includes manually entered or simulated counts. PIR sensors indicate activity and are not treated as accurate headcounts.</p>
  </main>
}

function Stat({ label, value, caption }) { return <div className="stat-card"><span className="stat-label">{label}</span><strong className="stat-value">{value}</strong><small>{caption}</small></div> }
