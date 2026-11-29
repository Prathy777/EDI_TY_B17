"""Buildings router — CRUD + Digital Twin state"""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional
from app.database import get_db
from app.models.building import Building
from app.models.user import User
from app.core.security import get_current_user, require_admin
from app.services.digital_twin import twin_registry, DEMO_BUILDING_GRAPH

router = APIRouter(prefix="/buildings", tags=["buildings"])


class BuildingCreate(BaseModel):
    name: str
    description: Optional[str] = None
    address: Optional[str] = None
    floors: int = 1


@router.get("/")
async def list_buildings(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    query = select(Building)
    if current_user.role not in ("ADMIN", "SECURITY"):
        query = query.where(Building.id == current_user.building_id)
    result = await db.execute(query)
    buildings = result.scalars().all()
    return [
        {
            "id": str(b.id),
            "name": b.name,
            "floors": b.floors,
            "overall_status": b.overall_status,
            "description": b.description,
        }
        for b in buildings
    ]


@router.get("/{building_id}")
async def get_building(building_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_member(current_user, building_id)
    b = await _get_or_404(building_id, db)
    return {
        "id": str(b.id),
        "name": b.name,
        "floors": b.floors,
        "overall_status": b.overall_status,
        "description": b.description,
        "address": b.address,
    }


@router.get("/{building_id}/graph")
async def get_building_graph(building_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Return the full building graph (nodes + edges) for map rendering."""
    _require_member(current_user, building_id)
    twin = twin_registry.get(building_id)
    if twin:
        return twin.to_dict()
    b = await _get_or_404(building_id, db)
    return b.graph_json or {}


@router.get("/{building_id}/state")
async def get_building_state(building_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Return current Digital Twin state (live status of all nodes/edges)."""
    _require_member(current_user, building_id)
    twin = twin_registry.get(building_id)
    if twin:
        return twin.to_dict()
    raise HTTPException(status_code=404, detail="Building twin not loaded")


@router.get("/{building_id}/cache")
async def get_offline_cache(building_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Return the offline Emergency Package for the mobile app to cache locally.
    Includes graph, exits, assembly points, emergency instructions.
    """
    _require_member(current_user, building_id)
    twin = twin_registry.get(building_id)
    b = await _get_or_404(building_id, db)

    graph = twin.to_dict() if twin else (b.graph_json or {})
    exits = []
    assembly_points = []
    if twin:
        exits = [n.to_dict() for n in twin.get_exits() if n.type.value == "EXIT"]
        assembly_points = [n.to_dict() for n in twin.get_exits() if n.type.value == "ASSEMBLY_POINT"]

    return {
        "building_id": building_id,
        "name": b.name,
        "graph": graph,
        "exits": exits,
        "assembly_points": assembly_points,
        "emergency_contacts": ["Security: 100", "Fire: 101", "Medical: 102"],
        "instructions": {
            "FIRE": "Stay low. Do not use lifts. Follow green exit signs. Proceed to assembly point.",
            "GAS_LEAK": "Do not operate electrical switches. Evacuate immediately. Assemble upwind.",
            "FLOODING": "Move to higher floors if ground floor flooded. Follow evacuation route.",
            "SMOKE": "Cover mouth. Stay low. Follow evacuation route away from smoke.",
            "STRUCTURAL_DAMAGE": "Do not use stairs near damaged areas. Follow admin guidance.",
        },
    }


@router.post("/", dependencies=[Depends(require_admin)])
async def create_building(req: BuildingCreate, db: AsyncSession = Depends(get_db)):
    b = Building(
        id=str(uuid.uuid4()),
        name=req.name,
        description=req.description,
        address=req.address,
        floors=req.floors,
        graph_json=DEMO_BUILDING_GRAPH,
    )
    db.add(b)
    await db.flush()
    await db.refresh(b)

    # Register in twin registry
    from app.services.digital_twin import BuildingDigitalTwin
    twin = BuildingDigitalTwin(b.id, b.name)
    twin.load_from_dict(DEMO_BUILDING_GRAPH)
    twin_registry.register(twin)

    return {"id": b.id, "name": b.name}


async def _get_or_404(building_id: str, db: AsyncSession) -> Building:
    result = await db.execute(select(Building).where(Building.id == building_id))
    b = result.scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Building not found")
    return b


def _require_member(current_user: User, building_id: str) -> None:
    if current_user.role not in ("ADMIN", "SECURITY") and current_user.building_id != building_id:
        raise HTTPException(status_code=403, detail="You are not a member of this building")
