import { useCallback, useEffect, useState } from 'react'
import { buildings, routing } from '../services/api'

export default function OccupantPage({ user, wsEvents = [], onLogout }) {
  const [state, setState] = useState(null)
  const [assignment, setAssignment] = useState(null)
  const [location, setLocation] = useState(user.current_node || '')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const buildingId = user.building_id || 'bldg_001'
  const load = useCallback(async () => {
    try {
      const [building, currentAssignment] = await Promise.all([buildings.state(buildingId), routing.assignment()])
      setState(building)
      setAssignment(currentAssignment)
      if (!location && user.current_node) setLocation(user.current_node)
    } catch (error) { setNotice(error.message) }
  }, [buildingId, location, user.current_node])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    const timer = setInterval(load, 8000)
    return () => clearInterval(timer)
  }, [load])
  useEffect(() => {
    if (wsEvents.some(event => ['EVACUATION_ALERT', 'ROUTE_ASSIGNED', 'ROUTE_UPDATED', 'GRAPH_UPDATED', 'EVACUATION_STATUS_UPDATED', 'EVACUATION_ALLOCATION_UPDATED'].includes(event.type))) load()
  }, [wsEvents, load])

  const rooms = (state?.nodes || []).filter(node => node.type === 'ROOM')
  const recommendedStair = assignment?.route_nodes?.map(nodeId => state?.nodes?.find(node => node.node_id === nodeId)).find(node => node?.type === 'STAIRCASE')
  const setMyLocation = async (event) => {
    event.preventDefault()
    setBusy(true)
    try { await routing.updateLocation(location); setNotice('Your current zone has been saved.') }
    catch (error) { setNotice(error.message) }
    finally { setBusy(false) }
  }
  const markSafe = async () => {
    if (!assignment?.incident_id) return
    setBusy(true)
    try { await routing.markAssignmentSafe(assignment.incident_id); await load(); setNotice('Your safe status has been recorded.') }
    catch (error) { setNotice(error.message) }
    finally { setBusy(false) }
  }

  return <main className="page occupant-page">
    <header className="occupant-header">
      <div><span className="map-kicker">RESQ · OCCUPANT GUIDANCE</span><h1>Hello, {user.name}</h1><p>Building: {state?.name || BUILDING_ID}</p></div>
      <button className="btn btn-ghost" onClick={onLogout}>Sign out</button>
    </header>
    {notice && <div className="card" role="status">{notice}</div>}
    {assignment?.status === 'NO_ACTIVE_INCIDENT' ? <section className="card occupant-safe-state"><div className="occupant-safe-icon">✓</div><h2>Building status: {state?.overall_status || 'Checking'}</h2><p>No active evacuation assignment. ResQ will refresh this page when an emergency is announced.</p></section> : assignment?.route_nodes ? <section className="card occupant-emergency">
      <div className="occupant-alert"><strong>Emergency: {assignment.emergency_type?.replace(/_/g, ' ')}</strong><span>Reported location: {state?.nodes?.find(node => node.node_id === assignment.emergency_location)?.label || assignment.emergency_location}</span></div>
      {assignment.route_changed && <div className="occupant-route-changed" role="status">Your route has changed because building conditions or route capacity changed. Follow the updated instructions below.</div>}
      <h2>Your assigned evacuation route</h2>
      <div className="occupant-destination"><div><small>Current zone</small><strong>{state?.nodes?.find(node => node.node_id === location)?.label || state?.nodes?.find(node => node.node_id === assignment.current_node)?.label || assignment.current_node}</strong></div><div><small>Recommended staircase</small><strong>{recommendedStair?.label || 'See route steps'}</strong></div></div>
      <ol className="occupant-route">{assignment.route_nodes.map((nodeId, index) => {
        const node = state?.nodes?.find(item => item.node_id === nodeId)
        return <li key={`${nodeId}-${index}`} className={node?.state?.status === 'DANGER' || node?.state?.blocked ? 'route-unsafe' : ''}><span>{index + 1}</span><div><strong>{node?.label || nodeId}</strong><small>{node?.state?.status === 'DANGER' || node?.state?.blocked ? 'Avoid this zone' : `Floor ${node?.floor ?? '—'} · ${node?.type || 'route point'}`}</small></div></li>
      })}</ol>
      {!!assignment.instructions?.length && <div className="occupant-instructions"><h3>Turn-by-turn instructions</h3><ol>{assignment.instructions.map((instruction, index) => <li key={`${index}-${instruction}`}>{instruction}</li>)}</ol></div>}
      <div className="occupant-destination"><div><small>Recommended exit</small><strong>{assignment.exit_label || assignment.exit_node}</strong></div><div><small>Assembly point</small><strong>{assignment.assembly_label || assignment.assembly_node}</strong></div></div>
      {assignment.status !== 'SAFE' ? <button className="btn btn-lg btn-success" onClick={markSafe} disabled={busy}>I’m Safe</button> : <div className="occupant-confirmed-safe">You are marked safe. Follow responder instructions at the assembly point.</div>}
    </section> : <section className="card occupant-safe-state"><h2>Waiting for your evacuation route</h2><p>Route assignments are issued by the building coordinator during an active incident.</p></section>}
    <section className="card occupant-location">
      <div className="card-header"><span className="card-title">Your current zone</span></div>
      <form onSubmit={setMyLocation} className="occupant-location-form"><select className="form-select" value={location} onChange={event => setLocation(event.target.value)} required><option value="">Select your room</option>{rooms.map(room => <option key={room.node_id} value={room.node_id}>{room.label} · Floor {room.floor}</option>)}</select><button className="btn btn-primary" disabled={busy || !location}>{busy ? 'Saving…' : 'Update zone'}</button></form>
      <p>Occupancy estimates may include simulated occupants and are not exact headcounts.</p>
    </section>
  </main>
}
