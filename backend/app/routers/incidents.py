"""Incidents router — full incident lifecycle"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from pydantic import BaseModel
from app.database import get_db
from app.models.incident import Incident, AuditLog, EvacuationSession
from app.models.user import User
from app.core.security import get_current_user, require_security_or_admin
from app.services.digital_twin import twin_registry, NodeStatus
from app.services.websocket_manager import ws_manager
from app.services.routing_engine import routing_engine
from app.services.allocation import allocate_evacuation

router = APIRouter(prefix="/incidents", tags=["incidents"])

VALID_TYPES = [
    "FIRE", "SMOKE", "GAS_LEAK", "FLOODING", "STRUCTURAL_DAMAGE",
    "BLOCKED_CORRIDOR", "BLOCKED_STAIRCASE", "BLOCKED_EXIT",
    "ELECTRICAL_HAZARD", "MEDICAL_EMERGENCY",
]
VALID_SEVERITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class ReportRequest(BaseModel):
    building_id: str
    type: str
    severity: str = "MEDIUM"
    origin_node: Optional[str] = None
    location_description: Optional[str] = None
    description: Optional[str] = None
    photo_url: Optional[str] = None


class BlockPathRequest(BaseModel):
    node_id: Optional[str] = None
    edge_id: Optional[str] = None


@router.get("/")
async def list_incidents(
    building_id: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    query = select(Incident)
    conditions = []
    if building_id:
        conditions.append(Incident.building_id == building_id)
    if state:
        conditions.append(Incident.state == state)
    if conditions:
        query = query.where(and_(*conditions))
    query = query.order_by(Incident.reported_at.desc())
    result = await db.execute(query)
    return [_incident_dict(i) for i in result.scalars().all()]


@router.get("/{incident_id}")
async def get_incident(incident_id: str, current_user: User = Depends(require_security_or_admin), db: AsyncSession = Depends(get_db)):
    i = await _get_incident_or_404(incident_id, db)
    return _incident_dict(i)


@router.post("/report")
async def report_incident(
    req: ReportRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if req.type not in VALID_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid incident type. Valid: {VALID_TYPES}")
    if req.severity not in VALID_SEVERITIES:
        raise HTTPException(status_code=400, detail=f"Invalid severity. Valid: {VALID_SEVERITIES}")
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != req.building_id:
        raise HTTPException(status_code=403, detail="You can only report incidents in your building")

    incident = Incident(
        building_id=req.building_id,
        type=req.type,
        severity=req.severity,
        state="REPORTED",
        origin_node=req.origin_node,
        location_description=req.location_description,
        description=req.description,
        photo_url=req.photo_url,
        reported_by=current_user.id,
        confidence=0.6,  # user report base confidence
        sources=[{"type": "USER_REPORT", "user_id": str(current_user.id), "confidence": 0.6}],
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)

    await _log(db, "USER", str(current_user.id), "INCIDENT_REPORTED", req.building_id, incident.id,
               {"type": req.type, "node": req.origin_node})

    # Notify admins
    await ws_manager.broadcast_to_admins({
        "type": "INCIDENT_CREATED",
        "incident": _incident_dict(incident),
        "message": f"New {incident.type} report from {current_user.name}",
    })

    return _incident_dict(incident)


@router.post("/{incident_id}/verify")
async def verify_incident(
    incident_id: str,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    incident = await _get_incident_or_404(incident_id, db)
    incident.state = "UNDER_VERIFICATION"
    incident.verified_by = current_user.id
    await db.flush()
    await _log(db, "ADMIN", str(current_user.id), "INCIDENT_UNDER_VERIFICATION",
               incident.building_id, incident.id, {})
    await ws_manager.broadcast_to_admins({"type": "INCIDENT_UPDATED", "incident": _incident_dict(incident)})
    return _incident_dict(incident)


@router.post("/{incident_id}/confirm")
async def confirm_incident(
    incident_id: str,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    incident = await _get_incident_or_404(incident_id, db)
    if incident.state not in ("REPORTED", "UNDER_VERIFICATION"):
        raise HTTPException(status_code=400, detail=f"Cannot confirm from state {incident.state}")

    incident.state = "ACTIVE"
    incident.confirmed_at = datetime.now(timezone.utc)
    incident.verified_by = current_user.id
    await db.flush()

    # Apply to Digital Twin
    building_id_str = str(incident.building_id)
    twin = twin_registry.get(building_id_str)
    if twin and incident.origin_node:
        changes = await twin.apply_incident(
            str(incident.id), incident.origin_node, incident.type
        )
        await ws_manager.broadcast_graph_update(building_id_str, changes)

    await _log(db, "ADMIN", str(current_user.id), "INCIDENT_CONFIRMED",
               incident.building_id, incident.id, {"type": incident.type})

    # Broadcast evacuation alert
    await ws_manager.broadcast_evacuation_alert(building_id_str, _incident_dict(incident))

    allocation = None
    if twin and incident.origin_node:
        try:
            allocation = await allocate_evacuation(db, incident, twin)
        except ValueError:
            # Incident activation must still succeed if no occupancy/location
            # data has been configured yet; admins can set it and allocate later.
            allocation = None

    response = _incident_dict(incident)
    if allocation is not None:
        response["evacuation_allocation"] = allocation
    return response


@router.post("/{incident_id}/reject")
async def reject_incident(
    incident_id: str,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    incident = await _get_incident_or_404(incident_id, db)
    incident.state = "REJECTED"
    await db.flush()
    await _log(db, "ADMIN", str(current_user.id), "INCIDENT_REJECTED",
               incident.building_id, incident.id, {})
    await ws_manager.broadcast_to_admins({"type": "INCIDENT_UPDATED", "incident": _incident_dict(incident)})
    return _incident_dict(incident)


@router.post("/{incident_id}/resolve")
async def resolve_incident(
    incident_id: str,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    incident = await _get_incident_or_404(incident_id, db)
    incident.state = "RESOLVED"
    incident.resolved_at = datetime.now(timezone.utc)
    await db.flush()

    building_id_str = str(incident.building_id)
    twin = twin_registry.get(building_id_str)
    if twin and incident.origin_node:
        await twin.resolve_incident(str(incident.id), incident.origin_node)
        delta = twin.get_state_delta()
        await ws_manager.broadcast_to_building(building_id_str, {
            "type": "INCIDENT_RESOLVED",
            "incident_id": incident_id,
            "graph_delta": delta,
            "message": "✅ All clear. The emergency has been resolved.",
        })

    await _log(db, "ADMIN", str(current_user.id), "INCIDENT_RESOLVED",
               incident.building_id, incident.id, {})
    return _incident_dict(incident)


@router.post("/{incident_id}/block-path")
async def block_path(
    incident_id: str,
    req: BlockPathRequest,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin/security marks a node or edge as blocked."""
    incident = await _get_incident_or_404(incident_id, db)
    building_id_str = str(incident.building_id)
    twin = twin_registry.get(building_id_str)
    if not twin:
        raise HTTPException(status_code=404, detail="Digital Twin not loaded")

    changes = []
    if req.node_id:
        twin.mark_node_blocked(str(incident.id), req.node_id)
        change = await twin.update_node_state(
            req.node_id, status=NodeStatus.BLOCKED, blocked=True
        )
        changes.append(change)

    if req.edge_id:
        twin.mark_edge_blocked(str(incident.id), req.edge_id)
        change = await twin.update_edge_state(
            req.edge_id, passable=False, blocked=True
        )
        changes.append(change)

    if changes:
        await ws_manager.broadcast_graph_update(building_id_str, changes)

        # Trigger rerouting for all active evacuation sessions
        result = await db.execute(
            select(EvacuationSession).where(
                and_(
                    EvacuationSession.building_id == incident.building_id,
                    EvacuationSession.status == "EVACUATING",
                )
            )
        )
        for session in result.scalars().all():
            if session.route_json:
                path_nodes = session.route_json.get("path_nodes", [])
                affected = routing_engine.check_route_affected(
                    path_nodes,
                    changed_node_id=req.node_id,
                    changed_edge_id=req.edge_id,
                    twin=twin,
                )
                if affected and session.current_node:
                    new_route = routing_engine.calculate_route(twin, session.current_node)
                    session.route_json = {
                        "path_nodes": new_route.path_nodes,
                        "instructions": new_route.instructions,
                        "total_distance_m": new_route.total_distance_m,
                        "total_time_s": new_route.total_time_s,
                        "safety_score": new_route.safety_score,
                        "target_label": new_route.target_label,
                    }
                    await ws_manager.broadcast_route_update(
                        building_id_str,
                        str(session.user_id),
                        session.route_json,
                        f"Path blocked: {req.node_id or req.edge_id}",
                    )

    await _log(db, "ADMIN", str(current_user.id), "PATH_BLOCKED",
               incident.building_id, incident.id,
               {"node_id": req.node_id, "edge_id": req.edge_id})

    allocation = None
    if changes and incident.state in ("ACTIVE", "CONFIRMED"):
        try:
            allocation = await allocate_evacuation(db, incident, twin)
        except ValueError:
            allocation = None
    return {"status": "blocked", "changes": len(changes), "evacuation_allocation": allocation}


# ---- helpers ----

async def _get_incident_or_404(incident_id: str, db: AsyncSession) -> Incident:
    try:
        iid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid incident ID")
    result = await db.execute(select(Incident).where(Incident.id == iid))
    i = result.scalar_one_or_none()
    if not i:
        raise HTTPException(status_code=404, detail="Incident not found")
    return i


async def _log(
    db: AsyncSession,
    actor_type: str, actor_id: str,
    action: str,
    building_id, incident_id,
    details: dict,
) -> None:
    log = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        building_id=building_id,
        incident_id=incident_id,
        details=details,
    )
    db.add(log)
    await db.flush()


def _incident_dict(i: Incident) -> dict:
    return {
        "id": str(i.id),
        "building_id": str(i.building_id),
        "type": i.type,
        "severity": i.severity,
        "state": i.state,
        "origin_node": i.origin_node,
        "affected_nodes": i.affected_nodes,
        "affected_edges": i.affected_edges,
        "confidence": i.confidence,
        "sources": i.sources,
        "description": i.description,
        "location_description": i.location_description,
        "photo_url": i.photo_url,
        "reported_by": str(i.reported_by) if i.reported_by else None,
        "reported_at": i.reported_at.isoformat() if i.reported_at else None,
        "confirmed_at": i.confirmed_at.isoformat() if i.confirmed_at else None,
        "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
    }
