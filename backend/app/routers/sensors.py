"""Sensors router — IoT sensor readings and admin simulation"""
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from app.database import get_db
from app.models.incident import SensorReading, Incident, AuditLog
from app.core.security import get_current_user, require_security_or_admin, require_sensor_ingest
from app.models.user import User
from app.services.mqtt_service import mqtt_service
from app.services.digital_twin import twin_registry, NodeStatus
from app.services.websocket_manager import ws_manager
from app.services.allocation import allocate_evacuation
import uuid

router = APIRouter(prefix="/sensors", tags=["sensors"])


class SensorReadingRequest(BaseModel):
    sensor_id: str
    building_id: str
    node_id: str
    sensor_type: str    # SMOKE | TEMPERATURE | GAS | MOTION | WATER_LEVEL | DOOR
    value: float
    unit: str = "normalized"
    alert: bool = False
    alert_threshold: Optional[float] = None
    battery: float = 1.0
    timestamp: Optional[str] = None


class SimulationEventRequest(BaseModel):
    """Used by admin simulation panel to trigger test events."""
    building_id: str
    incident_type: str          # FIRE | SMOKE | GAS_LEAK | ...
    origin_node: str
    severity: str = "HIGH"
    auto_confirm: bool = True   # auto-confirm without admin verification
    description: str = "Simulation event"
    drill_mode: bool = False


@router.get("/{building_id}")
async def get_sensor_status(building_id: str, current_user: User = Depends(require_security_or_admin), db: AsyncSession = Depends(get_db)):
    """Return latest reading per sensor for a building."""
    result = await db.execute(
        select(SensorReading)
        .where(SensorReading.building_id == building_id)
        .order_by(desc(SensorReading.timestamp))
        .limit(200)
    )
    readings = result.scalars().all()
    # Deduplicate: keep only latest per sensor
    seen = {}
    for r in readings:
        if r.sensor_id not in seen:
            seen[r.sensor_id] = r
    return [
        {
            "sensor_id": r.sensor_id,
            "node_id": r.node_id,
            "sensor_type": r.sensor_type,
            "value": r.value,
            "alert": r.alert,
            "timestamp": r.timestamp.isoformat(),
        }
        for r in seen.values()
    ]


@router.get("/{sensor_id}/history")
async def get_sensor_history(
    sensor_id: str,
    limit: int = Query(50, le=200),
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(SensorReading)
        .where(SensorReading.sensor_id == sensor_id)
        .order_by(desc(SensorReading.timestamp))
        .limit(limit)
    )
    return [
        {
            "id": r.id,
            "value": r.value,
            "alert": r.alert,
            "timestamp": r.timestamp.isoformat(),
        }
        for r in result.scalars().all()
    ]


@router.post("/reading")
async def submit_reading(
    req: SensorReadingRequest,
    authorized_device=Depends(require_sensor_ingest),
    db: AsyncSession = Depends(get_db),
):
    """
    IoT device submits a sensor reading.
    Also triggers MQTT service processing pipeline.
    """
    # Persist reading
    reading = SensorReading(
        sensor_id=req.sensor_id,
        building_id=req.building_id,
        node_id=req.node_id,
        sensor_type=req.sensor_type,
        value=req.value,
        alert=req.alert,
        alert_threshold=req.alert_threshold,
        raw_payload=req.model_dump(),
    )
    db.add(reading)
    await db.flush()

    # Process through MQTT service pipeline (sensor fusion, alert callbacks)
    await mqtt_service.process_reading(req.model_dump())

    # Broadcast sensor alert to admins
    if req.alert:
        await ws_manager.broadcast_to_admins({
            "type": "SENSOR_ALERT",
            "sensor_id": req.sensor_id,
            "building_id": req.building_id,
            "node_id": req.node_id,
            "sensor_type": req.sensor_type,
            "value": req.value,
        })

    return {"status": "received", "reading_id": reading.id}


@router.post("/simulate")
async def simulate_event(
    req: SimulationEventRequest,
    current_user: User = Depends(require_security_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Admin simulation panel: inject a test disaster event.
    Creates an incident and optionally auto-confirms it.
    """
    # Map incident type to sensor readings
    sensor_payloads = _incident_to_sensor_payloads(req)
    for payload in sensor_payloads:
        payload["building_id"] = req.building_id
        sr = SensorReading(
            sensor_id=payload["sensor_id"],
            building_id=req.building_id,
            node_id=req.origin_node,
            sensor_type=payload["sensor_type"],
            value=payload["value"],
            alert=True,
        )
        db.add(sr)
        await mqtt_service.process_reading(payload)

    # Create incident record
    incident = Incident(
        building_id=req.building_id,
        type=req.incident_type,
        severity=req.severity,
        state="REPORTED",
        origin_node=req.origin_node,
        description=req.description,
        reported_by=current_user.id,
        confidence=0.95,
        sources=[{"type": "DRILL" if req.drill_mode else "SIMULATION", "admin_id": str(current_user.id), "confidence": 0.95}],
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)

    twin = None
    if req.auto_confirm:
        incident.state = "ACTIVE"
        incident.confirmed_at = datetime.now(timezone.utc)
        incident.verified_by = current_user.id
        await db.flush()

        # Apply to Digital Twin
        twin = twin_registry.get(req.building_id)
        if twin:
            changes = await twin.apply_incident(str(incident.id), req.origin_node, req.incident_type)
            await ws_manager.broadcast_graph_update(req.building_id, changes)

        await ws_manager.broadcast_evacuation_alert(req.building_id, {
            "id": str(incident.id),
            "type": req.incident_type,
            "severity": req.severity,
            "origin_node": req.origin_node,
            "description": req.description,
            "state": "ACTIVE",
            "location_description": f"Node {req.origin_node}",
        })

    # Audit log
    log = AuditLog(
        actor_type="ADMIN",
        actor_id=str(current_user.id),
        action="DRILL_EVENT_RECORDED" if req.drill_mode else "SIMULATION_TRIGGERED",
        building_id=req.building_id,
        incident_id=incident.id,
        details={"incident_type": req.incident_type, "origin_node": req.origin_node, "drill": req.drill_mode},
    )
    db.add(log)
    await db.flush()

    allocation = None
    if req.auto_confirm and twin:
        try:
            allocation = await allocate_evacuation(db, incident, twin)
        except ValueError:
            allocation = None

    return {
        "status": "simulation_started",
        "incident_id": str(incident.id),
        "incident_state": incident.state,
        "evacuation_allocation": allocation,
    }


def _incident_to_sensor_payloads(req: SimulationEventRequest) -> list[dict]:
    """Generate realistic sensor readings for a given incident type."""
    base = {"node_id": req.origin_node}
    if req.incident_type == "FIRE":
        return [
            {**base, "sensor_id": f"sim_smoke_{req.origin_node}", "sensor_type": "SMOKE", "value": 0.88},
            {**base, "sensor_id": f"sim_temp_{req.origin_node}", "sensor_type": "TEMPERATURE", "value": 78.0},
        ]
    elif req.incident_type == "SMOKE":
        return [{**base, "sensor_id": f"sim_smoke_{req.origin_node}", "sensor_type": "SMOKE", "value": 0.80}]
    elif req.incident_type == "GAS_LEAK":
        return [{**base, "sensor_id": f"sim_gas_{req.origin_node}", "sensor_type": "GAS", "value": 0.75}]
    elif req.incident_type == "FLOODING":
        return [{**base, "sensor_id": f"sim_water_{req.origin_node}", "sensor_type": "WATER_LEVEL", "value": 0.65}]
    return []
