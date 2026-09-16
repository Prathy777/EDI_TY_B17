"""Routing router — evacuation route calculation and session management"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from pydantic import BaseModel
from app.database import get_db
from app.models.incident import EvacuationSession
from app.models.user import User
from app.core.security import get_current_user
from app.services.digital_twin import twin_registry
from app.services.routing_engine import routing_engine

router = APIRouter(prefix="/routing", tags=["routing"])


class StartSessionRequest(BaseModel):
    building_id: str
    incident_id: Optional[str] = None
    start_node: str
    accessibility_required: bool = False


class UpdateLocationRequest(BaseModel):
    current_node: str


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
async def get_exits(building_id: str):
    """Return all available exits and their current status."""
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
    try:
        bid = uuid.UUID(req.building_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid building_id")

    twin = twin_registry.get(req.building_id)
    if not twin:
        raise HTTPException(status_code=404, detail="Digital twin not loaded")

    route = routing_engine.calculate_route(twin, req.start_node, req.accessibility_required)
    route_json = {
        "path_nodes": route.path_nodes,
        "instructions": route.instructions,
        "total_distance_m": route.total_distance_m,
        "total_time_s": route.total_time_s,
        "safety_score": route.safety_score,
        "target_label": route.target_label,
    } if route.is_valid else {}

    incident_id = None
    if req.incident_id:
        try:
            incident_id = uuid.UUID(req.incident_id)
        except ValueError:
            pass

    session = EvacuationSession(
        user_id=current_user.id,
        incident_id=incident_id,
        building_id=bid,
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


@router.put("/session/{session_id}/location")
async def update_location(
    session_id: str,
    req: UpdateLocationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update user's current node during evacuation."""
    sid = uuid.UUID(session_id)
    result = await db.execute(
        select(EvacuationSession).where(
            and_(EvacuationSession.id == sid, EvacuationSession.user_id == current_user.id)
        )
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session.current_node = req.current_node
    current_user.current_node = req.current_node
    await db.flush()
    return {"status": "updated", "current_node": req.current_node}


@router.post("/session/{session_id}/safe")
async def mark_safe(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark user as safe — they've reached the assembly point."""
    sid = uuid.UUID(session_id)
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

    return {"status": "SAFE", "message": "You have been marked as safe. Stay at the assembly point."}
