"""Routing router — evacuation route calculation and session management"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func
from pydantic import BaseModel
from app.database import get_db
from app.models.incident import AuditLog, EvacuationSession
from app.models.user import User
from app.core.security import get_current_user, require_admin
from app.models.incident import EvacuationAllocation, EvacuationAssignment, Incident
from app.services.digital_twin import twin_registry
from app.services.routing_engine import routing_engine
from app.services.allocation import allocate_evacuation

router = APIRouter(prefix="/routing", tags=["routing"])


class StartSessionRequest(BaseModel):
    building_id: str
    incident_id: Optional[str] = None
    start_node: str
    accessibility_required: bool = False


class UpdateLocationRequest(BaseModel):
    current_node: str


class AllocationRequest(BaseModel):
    incident_id: str
    planning_horizon_minutes: int = 10


class MarkAssignmentSafeRequest(BaseModel):
    incident_id: str


@router.get("/evacuate")
async def get_evacuation_route(
    building_id: str = Query(...),
    start_node: str = Query(...),
    accessibility_required: bool = Query(False),
    current_user: User = Depends(get_current_user),
):
    """Calculate the safest evacuation route from start_node."""
    twin = twin_registry.get(building_id)
    if not twin:
        raise HTTPException(status_code=404, detail="Building digital twin not found")
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != building_id:
        raise HTTPException(status_code=403, detail="You are not a member of this building")

    result = routing_engine.calculate_route(twin, start_node, accessibility_required)
    if not result.is_valid:
        raise HTTPException(status_code=503, detail=result.error or "No safe route available")

    return {
        "path_nodes": result.path_nodes,
        "steps": [
            {
                "node_id": s.node_id,
                "label": s.label,
                "floor": s.floor,
                "instruction": s.instruction,
                "edge_type": s.edge_type,
                "distance_m": s.distance_m,
                "time_s": s.time_s,
            }
            for s in result.steps
        ],
        "instructions": result.instructions,
        "total_distance_m": result.total_distance_m,
        "total_time_s": result.total_time_s,
        "total_time_min": round(result.total_time_s / 60, 1),
        "safety_score": result.safety_score,
        "target_node_id": result.target_node_id,
        "target_label": result.target_label,
    }


@router.get("/exits/{building_id}")
async def get_exits(building_id: str, current_user: User = Depends(get_current_user)):
    """Return all available exits and their current status."""
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != building_id:
        raise HTTPException(status_code=403, detail="You are not a member of this building")
    twin = twin_registry.get(building_id)
    if not twin:
        raise HTTPException(status_code=404, detail="Building digital twin not found")

    exits = twin.get_exits()
    return [n.to_dict() for n in exits]


@router.post("/session")
async def start_evacuation_session(
    req: StartSessionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Start an evacuation session and return the initial route."""
    twin = twin_registry.get(req.building_id)
    if not twin:
        raise HTTPException(status_code=404, detail="Digital twin not loaded")
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != req.building_id:
        raise HTTPException(status_code=403, detail="You are not a member of this building")

    # If the centralized allocator has already issued an assignment for this
    # phone and incident, that persisted route is authoritative.
    assigned = None
    if req.incident_id:
        try:
            assignment_query = await db.execute(select(EvacuationAssignment).where(
                EvacuationAssignment.incident_id == uuid.UUID(req.incident_id),
                EvacuationAssignment.user_id == current_user.id,
            ).order_by(EvacuationAssignment.assignment_version.desc()).limit(1))
            assigned = assignment_query.scalar_one_or_none()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid incident_id")

    route = routing_engine.calculate_route(twin, req.start_node, req.accessibility_required)
    route_json = {
        "path_nodes": route.path_nodes,
        "instructions": route.instructions,
        "total_distance_m": route.total_distance_m,
        "total_time_s": route.total_time_s,
        "safety_score": route.safety_score,
        "target_label": route.target_label,
    } if route.is_valid else {}
    if assigned:
        route_json.update({
            "path_nodes": assigned.route_nodes,
            "target_label": twin.nodes[assigned.exit_node].label if assigned.exit_node in twin.nodes else assigned.exit_node,
            "exit_node": assigned.exit_node,
            "assembly_node": assigned.assembly_node,
            "assignment_version": assigned.assignment_version,
        })

    incident_id = None
    if req.incident_id:
        try:
            incident_id = uuid.UUID(req.incident_id)
        except ValueError:
            pass

    session = EvacuationSession(
        user_id=current_user.id,
        incident_id=incident_id,
        building_id=req.building_id,
        start_node=req.start_node,
        current_node=req.start_node,
        target_node=route.target_node_id if route.is_valid else None,
        route_json=route_json,
        status="EVACUATING",
    )
    db.add(session)
    await db.flush()
    await db.refresh(session)

    # Update user's current node
    current_user.current_node = req.start_node
    await db.flush()

    return {
        "session_id": str(session.id),
        "route": route_json,
        "is_valid": route.is_valid,
        "error": route.error,
    }


@router.post("/allocate", dependencies=[Depends(require_admin)])
async def allocate_incident_routes(
    req: AllocationRequest,
    db: AsyncSession = Depends(get_db),
):
    """Allocate current room populations and registered phones as one batch."""
    try:
        incident_id = uuid.UUID(req.incident_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid incident_id")
    result = await db.execute(select(Incident).where(Incident.id == incident_id).with_for_update())
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    if incident.state not in ("ACTIVE", "CONFIRMED"):
        raise HTTPException(status_code=409, detail="Only a confirmed active incident can start allocation")
    twin = twin_registry.get(incident.building_id)
    if not twin:
        raise HTTPException(status_code=404, detail="Building digital twin not loaded")
    try:
        return await allocate_evacuation(db, incident, twin, planning_horizon_minutes=req.planning_horizon_minutes)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/assignment")
async def my_evacuation_assignment(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return this authenticated user's latest persisted active assignment."""
    if not current_user.building_id:
        raise HTTPException(status_code=409, detail="Join a building before requesting an evacuation assignment")
    incident_result = await db.execute(select(Incident).where(
        Incident.building_id == current_user.building_id,
        Incident.state.in_(("ACTIVE", "CONFIRMED")),
    ).order_by(Incident.confirmed_at.desc().nullslast()).limit(1))
    incident = incident_result.scalar_one_or_none()
    if not incident:
        return {"status": "NO_ACTIVE_INCIDENT", "building_id": current_user.building_id}
    assignment_result = await db.execute(select(EvacuationAssignment).where(
        EvacuationAssignment.incident_id == incident.id,
        EvacuationAssignment.user_id == current_user.id,
    ).order_by(EvacuationAssignment.assignment_version.desc()).limit(1))
    assignment = assignment_result.scalar_one_or_none()
    if not assignment:
        return {"status": "NOT_IN_CURRENT_ALLOCATION", "incident_id": str(incident.id), "current_node": current_user.current_node}
    twin = twin_registry.get(current_user.building_id)
    prior_query = await db.execute(select(EvacuationAssignment).where(
        EvacuationAssignment.incident_id == incident.id,
        EvacuationAssignment.user_id == current_user.id,
        EvacuationAssignment.assignment_version == assignment.assignment_version - 1,
    ).limit(1)) if assignment.assignment_version > 1 else None
    prior = prior_query.scalar_one_or_none() if prior_query else None
    return {
        "status": assignment.status, "incident_id": str(incident.id),
        "emergency_type": incident.type, "emergency_location": incident.origin_node,
        "current_node": assignment.start_node, "route_nodes": assignment.route_nodes,
        "instructions": assignment.route_instructions,
        "route_changed": bool(prior and prior.route_nodes != assignment.route_nodes),
        "exit_node": assignment.exit_node, "exit_label": twin.nodes[assignment.exit_node].label if twin and assignment.exit_node in twin.nodes else assignment.exit_node,
        "assembly_node": assignment.assembly_node,
        "assembly_label": twin.nodes[assignment.assembly_node].label if twin and assignment.assembly_node in twin.nodes else assignment.assembly_node,
        "assignment_version": assignment.assignment_version,
        "assigned_at": assignment.assigned_at.isoformat(),
    }


@router.get("/allocation/{incident_id}", dependencies=[Depends(require_admin)])
async def get_allocation(incident_id: str, db: AsyncSession = Depends(get_db)):
    try:
        iid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid incident_id")
    incident_result = await db.execute(select(Incident).where(Incident.id == iid))
    incident = incident_result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    batch_result = await db.execute(select(EvacuationAllocation).where(EvacuationAllocation.incident_id == iid).order_by(EvacuationAllocation.assignment_version.desc()).limit(1))
    batch = batch_result.scalar_one_or_none()
    if batch is None:
        return {"incident_id": incident_id, "assignment_version": 0, "routes": [], "assignments": []}
    version = batch.assignment_version
    result = await db.execute(select(EvacuationAssignment, User).outerjoin(User, EvacuationAssignment.user_id == User.id).where(
        EvacuationAssignment.incident_id == iid, EvacuationAssignment.assignment_version == version
    ).order_by(EvacuationAssignment.participant_key))
    rows = result.all()
    twin = twin_registry.get(incident.building_id)
    route_map = {}
    assignments = []
    for assignment, user in rows:
        route_edges = []
        if twin:
            for left, right in zip(assignment.route_nodes, assignment.route_nodes[1:]):
                edge = next((edge for edge in twin.edges.values() if
                    (edge.from_node == left and edge.to_node == right) or
                    (edge.bidirectional and edge.from_node == right and edge.to_node == left)), None)
                if edge:
                    route_edges.append(edge)
        route = route_map.setdefault(assignment.exit_node, {
            "exit_node": assignment.exit_node,
            "exit_label": twin.nodes[assignment.exit_node].label if twin and assignment.exit_node in twin.nodes else assignment.exit_node,
            "assembly_node": assignment.assembly_node,
            "assembly_label": twin.nodes[assignment.assembly_node].label if twin and assignment.assembly_node in twin.nodes else assignment.assembly_node,
            "path_nodes": assignment.route_nodes,
            "occupants": 0,
            "registered_users": 0,
            "simulated_occupants": 0,
            "throughput_per_minute": min((edge.throughput_per_minute for edge in route_edges), default=0),
            "capacity_occupants": min((edge.capacity for edge in route_edges), default=0),
            "travel_time_s": sum(edge.traversal_time_s for edge in route_edges),
        })
        route["occupants"] += assignment.simulated_count or (1 if assignment.user_id else 0)
        route["simulated_occupants"] += assignment.simulated_count
        if assignment.user_id:
            route["registered_users"] += 1
            assignments.append({"user_id": str(assignment.user_id), "name": user.name if user else "Removed user", "start_node": assignment.start_node, "route_nodes": assignment.route_nodes, "instructions": assignment.route_instructions, "exit_node": assignment.exit_node, "status": assignment.status, "assigned_at": assignment.assigned_at.isoformat()})
    safe_users = sum(1 for assignment, _ in rows if assignment.user_id and assignment.status == "SAFE")
    active_users = sum(1 for assignment, _ in rows if assignment.user_id and assignment.status != "SAFE")
    simulated = sum(assignment.simulated_count for assignment, _ in rows)
    from app.services.websocket_manager import ws_manager
    return {
        "incident_id": incident_id, "assignment_version": version,
        "routes": list(route_map.values()), "assignments": assignments,
        "planning_horizon_minutes": batch.planning_horizon_minutes,
        "occupants_requested": batch.occupants_requested,
        "occupants_assigned": batch.occupants_assigned,
        "registered_users_assigned": batch.registered_users_assigned,
        "unassigned_by_origin": batch.unassigned_by_origin,
        "feasible": batch.feasible,
        "registered_users_safe": safe_users, "registered_users_evacuating": active_users,
        "simulated_occupants": simulated, "connected_users": ws_manager.connection_count(incident.building_id),
    }


@router.post("/assignment/safe")
async def mark_assignment_safe(
    req: MarkAssignmentSafeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        iid = uuid.UUID(req.incident_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid incident_id")
    result = await db.execute(select(EvacuationAssignment).where(
        EvacuationAssignment.incident_id == iid, EvacuationAssignment.user_id == current_user.id,
    ).order_by(EvacuationAssignment.assignment_version.desc()).limit(1).with_for_update())
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="No evacuation assignment exists for this user")
    assignment.status = "SAFE"
    current_user.current_node = assignment.assembly_node or assignment.exit_node
    current_user.last_seen = datetime.now(timezone.utc)
    await db.flush()
    db.add(AuditLog(actor_type="USER", actor_id=str(current_user.id), action="OCCUPANT_MARKED_SAFE",
                    building_id=assignment.building_id, incident_id=iid,
                    details={"assignment_version": assignment.assignment_version, "participant_key": assignment.participant_key}))
    event = {"type": "EVACUATION_STATUS_UPDATED", "user_id": str(current_user.id), "user_name": current_user.name, "status": "SAFE", "incident_id": req.incident_id}
    from app.services.websocket_manager import ws_manager
    await ws_manager.broadcast_to_admins({**event, "building_id": assignment.building_id})
    await ws_manager.broadcast_to_building(assignment.building_id, event)
    return {"status": "SAFE", "incident_id": req.incident_id}


@router.put("/session/{session_id}/location")
async def update_location(
    session_id: str,
    req: UpdateLocationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        sid = uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id")
    result = await db.execute(
        select(EvacuationSession).where(
            and_(EvacuationSession.id == sid, EvacuationSession.user_id == current_user.id)
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    twin = twin_registry.get(session.building_id)
    if not twin or req.current_node not in twin.nodes:
        raise HTTPException(status_code=422, detail="Location node is not part of this building")

    session.current_node = req.current_node
    current_user.current_node = req.current_node
    await db.flush()
    from app.services.websocket_manager import ws_manager
    await ws_manager.broadcast_to_admins({"type": "USER_LOCATION_UPDATED", "user_id": str(current_user.id), "building_id": session.building_id, "node_id": req.current_node})
    return {"status": "updated", "current_node": req.current_node}


@router.put("/location")
async def update_my_location(
    req: UpdateLocationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.building_id:
        raise HTTPException(status_code=409, detail="Join a building before updating your location")
    twin = twin_registry.get(current_user.building_id)
    if not twin or req.current_node not in twin.nodes:
        raise HTTPException(status_code=422, detail="Location node is not part of your building")
    current_user.current_node = req.current_node
    current_user.last_seen = datetime.now(timezone.utc)
    await db.flush()
    allocation = None
    if current_user.building_id:
        active_result = await db.execute(select(Incident).where(
            Incident.building_id == current_user.building_id,
            Incident.state.in_(("ACTIVE", "CONFIRMED")),
        ).order_by(Incident.confirmed_at.desc().nullslast()).limit(1))
        active_incident = active_result.scalar_one_or_none()
        twin = twin_registry.get(current_user.building_id)
        if active_incident and twin:
            try:
                allocation = await allocate_evacuation(db, active_incident, twin)
            except ValueError:
                allocation = None
    from app.services.websocket_manager import ws_manager
    await ws_manager.broadcast_to_admins({"type": "USER_LOCATION_UPDATED", "user_id": str(current_user.id), "user_name": current_user.name, "building_id": current_user.building_id, "node_id": req.current_node})
    return {"status": "updated", "current_node": req.current_node, "allocation": allocation}


@router.post("/session/{session_id}/safe")
async def mark_safe(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        sid = uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id")
    result = await db.execute(
        select(EvacuationSession).where(
            and_(EvacuationSession.id == sid, EvacuationSession.user_id == current_user.id)
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session.status = "SAFE"
    session.safe_at = datetime.now(timezone.utc)
    current_user.current_node = session.target_node
    await db.flush()
    db.add(AuditLog(actor_type="USER", actor_id=str(current_user.id), action="EVACUATION_SESSION_MARKED_SAFE",
                    building_id=session.building_id, incident_id=session.incident_id,
                    details={"session_id": str(session.id)}))

    if session.incident_id:
        assignment_result = await db.execute(select(EvacuationAssignment).where(
            EvacuationAssignment.incident_id == session.incident_id,
            EvacuationAssignment.user_id == current_user.id,
            EvacuationAssignment.status == "ASSIGNED",
        ).order_by(EvacuationAssignment.assignment_version.desc()).limit(1))
        assignment = assignment_result.scalar_one_or_none()
        if assignment:
            assignment.status = "SAFE"

    # Notify admins
    from app.services.websocket_manager import ws_manager
    await ws_manager.broadcast_to_admins({
        "type": "USER_SAFE",
        "user_id": str(current_user.id),
        "user_name": current_user.name,
        "building_id": str(session.building_id),
        "session_id": session_id,
        "safe_at": session.safe_at.isoformat(),
    })
    await ws_manager.broadcast_to_building(session.building_id, {
        "type": "EVACUATION_STATUS_UPDATED", "user_id": str(current_user.id),
        "user_name": current_user.name, "status": "SAFE", "session_id": session_id,
    })

    return {"status": "SAFE", "message": "You have been marked as safe. Stay at the assembly point."}
