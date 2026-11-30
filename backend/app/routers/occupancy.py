"""Room occupancy and infrastructure capacity controls."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user, require_admin
from app.database import get_db
from app.models.building import Building
from app.models.incident import AuditLog, EvacuationAssignment, Incident, RoomOccupancy
from app.models.user import User
from app.services.digital_twin import NodeType, twin_registry
from app.services.websocket_manager import ws_manager
from app.services.allocation import allocate_evacuation

router = APIRouter(prefix="/occupancy", tags=["occupancy"])
VALID_SOURCES = {"ADMIN_ESTIMATE", "SIMULATION", "SENSOR_ACTIVITY"}


class RoomOccupancyUpdate(BaseModel):
    maximum_capacity: int = Field(ge=1, le=10000)
    current_occupancy: int = Field(ge=0, le=10000)
    source: str = "ADMIN_ESTIMATE"


class LinkCapacityUpdate(BaseModel):
    maximum_occupancy: int = Field(ge=1, le=10000)
    throughput_per_minute: float = Field(gt=0, le=10000)


@router.get("/{building_id}")
async def occupancy_summary(
    building_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != building_id:
        raise HTTPException(status_code=403, detail="You are not a member of this building")
    result = await db.execute(select(RoomOccupancy).where(RoomOccupancy.building_id == building_id).order_by(RoomOccupancy.node_id))
    rooms = result.scalars().all()
    user_result = await db.execute(select(User.id, User.current_node).where(
        User.building_id == building_id, User.role == "USER", User.is_active.is_(True)
    ))
    occupants = user_result.all()
    connected_ids = ws_manager.get_connected_occupant_user_ids(building_id)
    registered_by_room: dict[str, int] = {}
    connected_by_room: dict[str, int] = {}
    for user_id, node_id in occupants:
        if node_id:
            registered_by_room[node_id] = registered_by_room.get(node_id, 0) + 1
            if str(user_id) in connected_ids:
                connected_by_room[node_id] = connected_by_room.get(node_id, 0) + 1

    incident_result = await db.execute(select(Incident).where(
        Incident.building_id == building_id,
        Incident.state.in_(("ACTIVE", "CONFIRMED")),
    ).order_by(Incident.confirmed_at.desc().nullslast()).limit(1))
    active_incident = incident_result.scalar_one_or_none()
    safe_occupants = 0
    if active_incident:
        assignment_result = await db.execute(select(EvacuationAssignment).where(
            EvacuationAssignment.incident_id == active_incident.id,
            EvacuationAssignment.user_id.is_not(None),
        ).order_by(desc(EvacuationAssignment.assignment_version), desc(EvacuationAssignment.assigned_at)))
        latest_by_user = {}
        for assignment in assignment_result.scalars().all():
            latest_by_user.setdefault(str(assignment.user_id), assignment)
        safe_occupants = sum(1 for assignment in latest_by_user.values() if assignment.status == "SAFE")

    twin = twin_registry.get(building_id)
    nodes = twin.nodes if twin else {}
    by_floor = {}
    room_items = []
    for room in rooms:
        node = nodes.get(room.node_id)
        floor = node.floor if node else None
        floor_key = str(floor) if floor is not None else "unknown"
        totals = by_floor.setdefault(floor_key, {"floor": floor, "current_occupancy": 0, "maximum_capacity": 0})
        totals["current_occupancy"] += room.current_occupancy
        totals["maximum_capacity"] += room.maximum_capacity
        room_items.append({
            "node_id": room.node_id,
            "room_name": node.label if node else room.node_id,
            "floor": floor,
            "maximum_capacity": room.maximum_capacity,
            "current_occupancy": room.current_occupancy,
            "occupancy_percent": round(room.current_occupancy / room.maximum_capacity * 100, 1),
            "source": room.source,
            "updated_at": room.updated_at.isoformat() if room.updated_at else None,
            "registered_occupants": registered_by_room.get(room.node_id, 0),
            "connected_occupants": connected_by_room.get(room.node_id, 0),
        })
    response = {
        "building_id": building_id,
        "current_occupancy": sum(room.current_occupancy for room in rooms),
        "estimated_people": sum(room.current_occupancy for room in rooms),
        "maximum_capacity": sum(room.maximum_capacity for room in rooms),
        "floors": list(by_floor.values()), "rooms": room_items,
        "registered_occupants": len(occupants),
        "connected_users": len(connected_ids),
        "safe_occupants": safe_occupants,
        "active_incident_id": str(active_incident.id) if active_incident else None,
    }
    if current_user.role in ("ADMIN", "SECURITY") and twin:
        response["links"] = [{"edge_id": edge.edge_id, "from_node": edge.from_node, "to_node": edge.to_node, "maximum_occupancy": edge.capacity, "throughput_per_minute": edge.throughput_per_minute, "occupancy_estimate": edge.occupancy_estimate, "congestion": edge.state.congestion, "available": edge.state.passable and not edge.state.blocked} for edge in twin.edges.values()]
    return response


@router.put("/{building_id}/{node_id}")
async def update_room_occupancy(
    building_id: str,
    node_id: str,
    req: RoomOccupancyUpdate,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if req.current_occupancy > req.maximum_capacity:
        raise HTTPException(status_code=422, detail="Current occupancy cannot exceed the configured room capacity")
    if req.source not in VALID_SOURCES:
        raise HTTPException(status_code=422, detail=f"source must be one of {sorted(VALID_SOURCES)}")
    twin = twin_registry.get(building_id)
    node = twin.nodes.get(node_id) if twin else None
    if not node or node.type != NodeType.ROOM:
        raise HTTPException(status_code=404, detail="Room node not found")
    result = await db.execute(select(RoomOccupancy).where(RoomOccupancy.building_id == building_id, RoomOccupancy.node_id == node_id).with_for_update())
    row = result.scalar_one_or_none()
    if row is None:
        row = RoomOccupancy(building_id=building_id, node_id=node_id, maximum_capacity=req.maximum_capacity, current_occupancy=req.current_occupancy)
        db.add(row)
    row.maximum_capacity = req.maximum_capacity
    row.current_occupancy = req.current_occupancy
    row.source = req.source
    row.updated_by = current_user.id
    row.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(actor_type="ADMIN", actor_id=str(current_user.id), action="ROOM_OCCUPANCY_UPDATED",
                    building_id=building_id, details={"node_id": node_id, "capacity": req.maximum_capacity,
                                                      "occupancy": req.current_occupancy, "source": req.source}))
    node.capacity = req.maximum_capacity
    node.current_occupancy = req.current_occupancy
    await db.flush()
    allocation = await _reallocate_active(db, building_id, twin)
    payload = {"building_id": building_id, "node_id": node_id, "maximum_capacity": row.maximum_capacity, "current_occupancy": row.current_occupancy, "source": row.source, "updated_at": row.updated_at.isoformat()}
    payload["allocation"] = allocation
    await ws_manager.broadcast_to_building(building_id, {"type": "ROOM_OCCUPANCY_UPDATED", "data": payload})
    return payload


@router.put("/{building_id}/links/{edge_id}")
async def update_link_capacity(
    building_id: str,
    edge_id: str,
    req: LinkCapacityUpdate,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    twin = twin_registry.get(building_id)
    edge = twin.edges.get(edge_id) if twin else None
    if not edge:
        raise HTTPException(status_code=404, detail="Building link not found")
    building_result = await db.execute(select(Building).where(Building.id == building_id).with_for_update())
    building = building_result.scalar_one_or_none()
    if not building:
        raise HTTPException(status_code=404, detail="Building not found")
    edge.capacity = req.maximum_occupancy
    edge.throughput_per_minute = req.throughput_per_minute
    db.add(AuditLog(actor_type="ADMIN", actor_id=str(current_user.id), action="LINK_CAPACITY_UPDATED",
                    building_id=building_id, details={"edge_id": edge_id, "maximum_occupancy": req.maximum_occupancy,
                                                      "throughput_per_minute": req.throughput_per_minute}))
    if building.graph_json:
        graph = dict(building.graph_json)
        graph["edges"] = [dict(item, capacity=req.maximum_occupancy, throughput_per_minute=req.throughput_per_minute) if item.get("edge_id") == edge_id else item for item in graph.get("edges", [])]
        building.graph_json = graph
    await db.flush()
    allocation = await _reallocate_active(db, building_id, twin)
    await ws_manager.broadcast_to_building(building_id, {"type": "LINK_CAPACITY_UPDATED", "data": {"edge_id": edge_id, "maximum_occupancy": edge.capacity, "throughput_per_minute": edge.throughput_per_minute}})
    return {"edge_id": edge_id, "maximum_occupancy": edge.capacity, "throughput_per_minute": edge.throughput_per_minute, "allocation": allocation}


async def _reallocate_active(db: AsyncSession, building_id: str, twin):
    result = await db.execute(select(Incident).where(Incident.building_id == building_id, Incident.state.in_(("ACTIVE", "CONFIRMED"))).order_by(Incident.confirmed_at.desc().nullslast()).limit(1))
    incident = result.scalar_one_or_none()
    if not incident:
        return None
    try:
        return await allocate_evacuation(db, incident, twin)
    except ValueError:
        return None
