"""
ResQ Emergency Management — FastAPI Application Entry Point
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.services.digital_twin import twin_registry
from app.services.mqtt_service import mqtt_service
from app.services.websocket_manager import ws_manager
from app.routers import auth, buildings, incidents, routing, sensors, websocket

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("resq")


# ─────────────────────────────────────────────────────────────────────────────
# Startup / Shutdown
# ─────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 ResQ starting up…")

    # 1. Initialise database tables
    await init_db()
    logger.info("✅ Database initialised")

    # 2. Load demo building digital twin
    demo_twin = twin_registry.load_demo_building()
    logger.info(f"✅ Digital Twin loaded: {demo_twin.name} ({len(demo_twin.nodes)} nodes, {len(demo_twin.edges)} edges)")

    # 3. Register Digital Twin change → WebSocket broadcast callback
    async def on_twin_change(building_id: str, change: dict):
        await ws_manager.broadcast_to_building(building_id, {
            "type": "GRAPH_UPDATED",
            "building_id": building_id,
            "change": change,
        })
    demo_twin.register_change_callback(on_twin_change)

    # 4. Register MQTT alert → incident auto-creation callback
    async def on_sensor_alert(reading):
        building_id = reading.building_id
        twin = twin_registry.get(building_id)
        if not twin:
            return
        confidence, incident_type = mqtt_service.fuse_node_confidence(reading.node_id)
        if confidence >= 0.7:
            logger.warning(
                f"⚠️  Sensor fusion: {incident_type} confidence={confidence:.2f} at {reading.node_id}"
            )
            await ws_manager.broadcast_to_admins({
                "type": "AUTO_INCIDENT_SUGGESTION",
                "building_id": building_id,
                "node_id": reading.node_id,
                "incident_type": incident_type,
                "confidence": confidence,
                "message": f"Sensor fusion suggests {incident_type} at {reading.node_id} (confidence: {confidence:.0%})",
            })

    mqtt_service.register_alert_callback(on_sensor_alert)

    # 5. Start MQTT client in background (non-blocking)
    if settings.MQTT_HOST:
        asyncio.create_task(
            mqtt_service.start(settings.MQTT_HOST, settings.MQTT_PORT,
                               settings.MQTT_USERNAME, settings.MQTT_PASSWORD)
        )
        logger.info(f"✅ MQTT client connecting to {settings.MQTT_HOST}:{settings.MQTT_PORT}")

    logger.info("✅ ResQ ready!")
    yield

    # Shutdown
    mqtt_service.stop()
    logger.info("ResQ shut down.")


# ─────────────────────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Smart Building Digital Twin for Disaster Alert and Dynamic Evacuation Guidance",
    lifespan=lifespan,
)

# CORS — allow admin dashboard and mobile dev servers
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Routers
# ─────────────────────────────────────────────────────────────────────────────

app.include_router(auth.router)
app.include_router(buildings.router)
app.include_router(incidents.router)
app.include_router(routing.router)
app.include_router(sensors.router)
app.include_router(websocket.router)


# ─────────────────────────────────────────────────────────────────────────────
# Health & Root
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "operational",
        "mode": settings.RESQ_MODE,
        "docs": "/docs",
    }


@app.get("/health")
async def health():
    twins = twin_registry.all()
    return {
        "status": "healthy",
        "digital_twins": len(twins),
        "buildings": [
            {"id": t.building_id, "name": t.name, "status": t.overall_status.value}
            for t in twins
        ],
    }
