"""
ResQ Emergency Management — FastAPI Application Entry Point
"""
import asyncio
import copy
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi import Request
from fastapi.responses import JSONResponse

from sqlalchemy import select
from app.config import settings
from app.database import init_db, AsyncSessionLocal
from app.models.building import Building
from app.models.user import User
from app.models.incident import RoomOccupancy
from app.core.security import hash_password
from app.services.digital_twin import twin_registry, BuildingDigitalTwin, DEMO_BUILDING_GRAPH
from app.services.mqtt_service import mqtt_service
from app.services.websocket_manager import ws_manager
from app.routers import auth, buildings, incidents, routing, sensors, websocket, occupancy, operator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("resq")


# ─────────────────────────────────────────────────────────────────────────────
# Startup / Shutdown
# ─────────────────────────────────────────────────────────────────────────────

async def _seed_initial_data():
    async with AsyncSessionLocal() as db:
        # Seed demo building
        result = await db.execute(select(Building).where(Building.id == "bldg_001"))
        building = result.scalar_one_or_none()
        if not building:
            building = Building(
                id="bldg_001",
                name="Engineering Block A",
                description="Demo building for ResQ Emergency Management",
                address="Campus Main Road",
                floors=3,
                graph_json=DEMO_BUILDING_GRAPH,
                overall_status="SAFE",
            )
            db.add(building)
            await db.commit()
            logger.info("✅ Demo building seeded in database: bldg_001")
        else:
            # Add newly introduced demo nodes/edges without overwriting
            # administrator-configured values already saved in PostgreSQL.
            graph = copy.deepcopy(building.graph_json or {"nodes": [], "edges": []})
            for key in ("nodes", "edges"):
                stored = {item.get("node_id" if key == "nodes" else "edge_id"): item for item in graph.get(key, [])}
                defaults = {item.get("node_id" if key == "nodes" else "edge_id"): item for item in DEMO_BUILDING_GRAPH.get(key, [])}
                for item_id, default_item in defaults.items():
                    stored.setdefault(item_id, default_item)
                graph[key] = list(stored.values())
            building.graph_json = graph
            # Persist newly introduced demo graph nodes and links even when
            # room occupancy rows were already seeded on an earlier startup.
            await db.commit()

        room_result = await db.execute(select(RoomOccupancy).where(RoomOccupancy.building_id == "bldg_001").limit(1))
        if room_result.scalar_one_or_none() is None:
            for node in DEMO_BUILDING_GRAPH.get("nodes", []):
                if node.get("type") != "ROOM":
                    continue
                db.add(RoomOccupancy(
                    building_id="bldg_001", node_id=node["node_id"],
                    maximum_capacity=35 if node["node_id"] == "n_201" else node.get("capacity", 50),
                    current_occupancy=30 if node["node_id"] == "n_201" else 0,
                    source="SIMULATION" if node["node_id"] == "n_201" else "ADMIN_ESTIMATE",
                ))
            await db.commit()
            logger.info("✅ Demo room capacities seeded; Room 201 starts at 30/35 simulated occupants")

        # Bootstrap an admin only when an operator supplies credentials.
        if settings.BOOTSTRAP_ADMIN_EMAIL and settings.BOOTSTRAP_ADMIN_PASSWORD:
            result = await db.execute(select(User).where(User.email == settings.BOOTSTRAP_ADMIN_EMAIL))
            admin = result.scalar_one_or_none()
        else:
            admin = True
        if not admin:
            admin = User(
                name=settings.BOOTSTRAP_ADMIN_NAME,
                email=settings.BOOTSTRAP_ADMIN_EMAIL,
                password_hash=hash_password(settings.BOOTSTRAP_ADMIN_PASSWORD),
                role="ADMIN",
                building_id="bldg_001",
                is_active=True,
            )
            db.add(admin)
            await db.commit()
            logger.info("✅ Bootstrap administrator created from environment configuration")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 ResQ starting up…")

    # 1. Initialise database tables
    await init_db()
    logger.info("✅ Database initialised")

    # 2. Seed default building and admin user
    await _seed_initial_data()

    # 3. Load demo building digital twin
    async with AsyncSessionLocal() as db:
        building_result = await db.execute(select(Building).where(Building.id == "bldg_001"))
        demo_building = building_result.scalar_one()
        demo_twin = BuildingDigitalTwin(demo_building.id, demo_building.name)
        demo_twin.load_from_dict(demo_building.graph_json or DEMO_BUILDING_GRAPH)
        occupancy_result = await db.execute(select(RoomOccupancy).where(RoomOccupancy.building_id == demo_building.id))
        for room in occupancy_result.scalars().all():
            node = demo_twin.nodes.get(room.node_id)
            if node:
                node.capacity = room.maximum_capacity
                node.current_occupancy = room.current_occupancy
        twin_registry.register(demo_twin)
    logger.info(f"✅ Digital Twin loaded: {demo_twin.name} ({len(demo_twin.nodes)} nodes, {len(demo_twin.edges)} edges)")

    # 4. Register Digital Twin change → WebSocket broadcast callback
    async def on_twin_change(building_id: str, change: dict):
        await ws_manager.broadcast_to_building(building_id, {
            "type": "GRAPH_UPDATED",
            "building_id": building_id,
            "change": change,
        })
    demo_twin.register_change_callback(on_twin_change)

    # 5. Register MQTT alert → incident auto-creation callback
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

    # 6. Start MQTT client in background (non-blocking)
    mqtt_task = None
    if settings.MQTT_HOST:
        mqtt_task = asyncio.create_task(
            mqtt_service.start(settings.MQTT_HOST, settings.MQTT_PORT,
                               settings.MQTT_USERNAME, settings.MQTT_PASSWORD)
        )
        logger.info(f"✅ MQTT client connecting to {settings.MQTT_HOST}:{settings.MQTT_PORT}")

    logger.info("✅ ResQ ready!")
    yield

    # Shutdown
    mqtt_service.stop()
    if mqtt_task and not mqtt_task.done():
        mqtt_task.cancel()
        try:
            await mqtt_task
        except (asyncio.CancelledError, Exception):
            pass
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

# Per-process sliding-window limits for browser/API clients. Put the API behind
# a trusted reverse proxy and use a shared store (e.g. Redis) for multi-worker deployments.
_request_buckets = defaultdict(deque)
_RATE_LIMITS = {"/auth/login": (10, 60), "/auth/register": (5, 60), "/incidents/report": (20, 60), "/sensors/simulate": (10, 60)}
_last_bucket_prune = 0.0

@app.middleware("http")
async def rate_limit_sensitive_routes(request: Request, call_next):
    global _last_bucket_prune
    rule = _RATE_LIMITS.get(request.url.path)
    if rule:
        limit, window = rule
        # Only trust the socket peer here; forwarded headers are user supplied
        # unless an explicitly trusted proxy normalizes them first.
        client = request.client.host if request.client else "unknown"
        key = (client, request.url.path)
        now = time.monotonic()
        if now - _last_bucket_prune > 60:
            stale = [bucket_key for bucket_key, values in _request_buckets.items() if not values or now - values[-1] >= 60]
            for bucket_key in stale:
                _request_buckets.pop(bucket_key, None)
            _last_bucket_prune = now
        bucket = _request_buckets[key]
        while bucket and now - bucket[0] >= window:
            bucket.popleft()
        if len(bucket) >= limit:
            return JSONResponse({"detail": "Too many requests; retry shortly."}, status_code=429, headers={"Retry-After": str(window)})
        bucket.append(now)
    return await call_next(request)

# CORS — allow admin dashboard and mobile dev servers
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()],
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
app.include_router(occupancy.router)
app.include_router(operator.router)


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
