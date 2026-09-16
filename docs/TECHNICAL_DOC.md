# ResQ — Technical Documentation

> Smart Building Digital Twin for Disaster Alert and Dynamic Evacuation Guidance

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Architecture](#2-architecture)
3. [Digital Twin Data Model](#3-digital-twin-data-model)
4. [Building Graph Representation](#4-building-graph-representation)
5. [Routing Engine](#5-routing-engine)
6. [Incident State Machine](#6-incident-state-machine)
7. [IoT Integration](#7-iot-integration)
8. [Real-Time Communication](#8-real-time-communication)
9. [Multi-Channel Alert System](#9-multi-channel-alert-system)
10. [Offline-First Strategy](#10-offline-first-strategy)
11. [Communication Resilience](#11-communication-resilience)
12. [Authentication and Security](#12-authentication-and-security)
13. [Admin Dashboard](#13-admin-dashboard)
14. [Mobile Application](#14-mobile-application)
15. [Database Schema](#15-database-schema)
16. [API Reference](#16-api-reference)
17. [IoT Simulator](#17-iot-simulator)
18. [Deployment](#18-deployment)
19. [Testing and Evaluation](#19-testing-and-evaluation)
20. [Limitations and Future Work](#20-limitations-and-future-work)

---

## 1. System Overview

ResQ is an emergency management platform for buildings that combines:

- A **Digital Twin** — a live virtual representation of the physical building
- **IoT-based disaster detection** — smoke, temperature, gas, motion sensors
- **Human disaster reporting** — users can report incidents via the app
- **Emergency verification** — multi-source verification before alerts fire
- **Dynamic evacuation routing** — safest path, not shortest path
- **Multi-channel communication** — internet push, local Wi-Fi, BLE fallback
- **Offline-first design** — cached building data works without internet

### Core Question

> *"When an emergency occurs inside or near a building, how can we quickly identify the danger, notify affected occupants, tell them where to evacuate, and continuously provide the safest available evacuation route even when internet connectivity becomes unreliable?"*

### What ResQ Is NOT

- Not a simple fire alarm
- Not an AI/ML project
- Not a static evacuation map system
- Not just an IoT sensor dashboard
- Not a shortest-path navigation app

### What ResQ IS

An integrated platform where:

```
Physical Events → Digital Twin → Smart Routing → User Guidance
```

The Digital Twin is the central nervous system. Everything reads from it and writes to it.

---

## 2. Architecture

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      PHYSICAL BUILDING                           │
│                                                                   │
│   ┌─────────────┐                    ┌──────────────────────┐   │
│   │ IoT Sensors │                    │      Occupants       │   │
│   │ (ESP32/Sim) │                    │  (ResQ Mobile App)   │   │
│   └──────┬──────┘                    └──────────┬───────────┘   │
│          │ MQTT                                  │ HTTPS/WS      │
└──────────┼──────────────────────────────────────┼───────────────┘
           │                                       │
           ▼                                       ▼
┌──────────────────────────────────────────────────────────────────┐
│                     EMERGENCY BACKEND (FastAPI)                   │
│                                                                   │
│  ┌─────────────┐   ┌──────────────┐   ┌──────────────────────┐  │
│  │ MQTT Gateway│   │  REST API    │   │   WebSocket Server   │  │
│  │  (Mosquitto)│   │  (FastAPI)   │   │   (FastAPI WS)       │  │
│  └──────┬──────┘   └──────┬───────┘   └──────────┬───────────┘  │
│         └─────────────────┼──────────────────────┘              │
│                           │                                       │
│                    ┌──────▼──────┐                               │
│                    │  DIGITAL    │                               │
│                    │   TWIN      │                               │
│                    │  MANAGER   │                               │
│                    └──────┬──────┘                               │
│                           │                                       │
│         ┌─────────────────┼─────────────────┐                   │
│         ▼                 ▼                 ▼                   │
│  ┌─────────────┐  ┌──────────────┐  ┌─────────────┐           │
│  │  Incident   │  │   Routing    │  │    Alert    │           │
│  │  Manager   │  │   Engine     │  │   Service   │           │
│  └─────────────┘  └──────────────┘  └─────────────┘           │
│                                                                   │
│                    ┌──────────────┐                              │
│                    │  PostgreSQL  │                              │
│                    │  + PostGIS   │                              │
│                    └──────────────┘                              │
└──────────────────────────────────────────────────────────────────┘
           │                       │                      │
           ▼                       ▼                      ▼
   ┌───────────────┐      ┌────────────────┐    ┌───────────────┐
   │  Admin React  │      │  FCM Push      │    │  Local Wi-Fi  │
   │  Dashboard    │      │  Notification  │    │  Broadcast    │
   └───────────────┘      └────────────────┘    └───────────────┘
                                   │
                                   ▼
                          ┌─────────────────┐
                          │  Flutter Mobile │
                          │      App        │
                          └─────────────────┘
```

### Component Responsibilities

| Component | Responsibility |
|---|---|
| **IoT MQTT Gateway** | Receives sensor payloads, normalises them, forwards to Digital Twin |
| **Digital Twin Manager** | Maintains current state of every node and edge in the building graph |
| **Incident Manager** | Handles incident lifecycle: REPORTED → VERIFIED → ACTIVE → RESOLVED |
| **Routing Engine** | Computes safest evacuation paths using weighted graph traversal |
| **Alert Service** | Dispatches alerts via FCM (internet), local WebSocket (Wi-Fi), BLE (fallback) |
| **Admin Dashboard** | Operator view with simulation, verification, and monitoring |
| **Mobile App** | Occupant-facing: alerts, map, evacuation steps, reporting, I'm Safe |

---

## 3. Digital Twin Data Model

The Digital Twin is NOT a 3D model. It is a **live data structure** that mirrors the current state of the physical building.

### Building Object

```json
{
  "building_id": "bldg_001",
  "name": "Engineering Block A",
  "floors": 4,
  "graph": { ... },
  "state": {
    "overall_status": "EMERGENCY",
    "active_incidents": ["inc_042"],
    "last_updated": "2026-09-16T14:23:01Z"
  }
}
```

### Node Object (Room / Corridor / Staircase / Exit)

```json
{
  "node_id": "n_17",
  "label": "Lab 204",
  "type": "ROOM",
  "floor": 2,
  "position": { "x": 320, "y": 180 },
  "capacity": 40,
  "current_occupancy": 12,
  "sensors": ["sensor_smoke_204", "sensor_temp_204"],
  "state": {
    "status": "DANGER",
    "hazard_type": "FIRE",
    "hazard_level": 0.95,
    "blocked": false,
    "last_updated": "2026-09-16T14:23:01Z"
  }
}
```

#### Node Types

| Type | Description |
|---|---|
| `ROOM` | Standard room or lab |
| `CORRIDOR` | Corridor or hallway |
| `JUNCTION` | Corridor intersection |
| `STAIRCASE` | Stairway (connects floors) |
| `LIFT` | Elevator (disabled during emergencies) |
| `EXIT` | Building exit door |
| `ASSEMBLY_POINT` | Designated outdoor safe zone |
| `DOOR` | Door between areas |

#### Node Status Values

| Status | Meaning |
|---|---|
| `SAFE` | No known hazard |
| `CAUTION` | Possible risk, monitoring |
| `DANGER` | Active hazard present |
| `BLOCKED` | Physically impassable |
| `EVACUATING` | Currently being evacuated |
| `CLEARED` | Hazard resolved |

### Edge Object (Movement Path)

```json
{
  "edge_id": "e_42",
  "from_node": "n_17",
  "to_node": "n_18",
  "type": "CORRIDOR",
  "distance_m": 24.5,
  "traversal_time_s": 20,
  "bidirectional": true,
  "capacity": 80,
  "accessibility": true,
  "state": {
    "passable": true,
    "hazard_level": 0.0,
    "congestion": 0.1,
    "blocked": false
  }
}
```

#### Edge Types

| Type | Description |
|---|---|
| `CORRIDOR` | Horizontal passage |
| `DOOR` | Door connection |
| `STAIRCASE` | Vertical passage between floors |
| `RAMP` | Accessible incline |
| `WALKWAY` | Outdoor path to assembly point |

---

## 4. Building Graph Representation

### Graph Design

The building is represented as a **weighted directed graph** G = (V, E):

- **V (Vertices)** = all navigable locations (rooms, junctions, exits, etc.)
- **E (Edges)** = all passable connections (corridors, doors, staircases)

### Example Graph (Floor 2)

```
[Room 201] ──── [Corridor A] ──── [Junction J1] ──── [Staircase A] ──── [Exit A]
                                        │
                                  [Corridor B] ──── [Staircase B] ──── [Exit B]
                                        │
                                   [Lab 204] (FIRE)
```

### Edge Weight Calculation

The routing engine uses a **composite safety cost** instead of raw distance:

```
edge_cost = (
    distance_weight   × normalized_distance
  + hazard_weight     × hazard_level          # 0.0 (safe) to 1.0 (deadly)
  + congestion_weight × congestion_level       # 0.0 (empty) to 1.0 (full)
  + blocked_penalty                            # ∞ if blocked
  + floor_change_penalty                       # extra cost for staircases
)
```

Default weight configuration:
```python
DISTANCE_WEIGHT    = 1.0
HAZARD_WEIGHT      = 10.0   # safety >> distance
CONGESTION_WEIGHT  = 2.0
FLOOR_CHANGE_COST  = 15.0
BLOCKED_PENALTY    = float('inf')
```

### Dynamic State Updates

When an event occurs (e.g., smoke detected in Corridor A):

1. Digital Twin Manager receives event
2. Updates `node.state.hazard_level` and `edge.state.hazard_level` for affected node/edges
3. Broadcasts `GRAPH_STATE_CHANGED` event via WebSocket
4. Routing Engine re-evaluates all active user routes
5. Users on affected routes receive `ROUTE_UPDATED` notification

---

## 5. Routing Engine

### Algorithm Selection

| Algorithm | Pros | Cons | Use Case |
|---|---|---|---|
| **Dijkstra** | Optimal, simple, well-understood | O((V+E) log V) | Static or slowly changing graphs |
| **A\*** | Faster with good heuristic | Needs coordinate system | When spatial layout is available |
| **Dynamic Dijkstra** | Handles live edge weight changes | More complex | Real-time rerouting ✓ |

**Selected**: Dijkstra with dynamic edge weight updates.  
**Rationale**: The building graph is small (typically <500 nodes), so Dijkstra's performance is excellent. A* would add minimal benefit at this scale. Dynamic weight updates handle the rerouting requirement cleanly.

### Routing Process

```python
def calculate_evacuation_route(
    graph: BuildingGraph,
    start_node: str,
    user_accessibility_needs: bool = False
) -> RouteResult:

    # 1. Filter out blocked nodes and edges
    safe_graph = graph.get_traversable_subgraph()

    # 2. Identify all reachable exit/assembly nodes
    targets = safe_graph.get_nodes_by_type(['EXIT', 'ASSEMBLY_POINT'])

    # 3. Run Dijkstra from start to all targets
    # Edge weights use composite safety cost
    paths = dijkstra_multi_target(safe_graph, start_node, targets)

    # 4. Select best (lowest cost) path
    best_path = min(paths, key=lambda p: p.total_cost)

    # 5. Return route with instructions
    return RouteResult(
        path=best_path.nodes,
        instructions=generate_instructions(best_path),
        estimated_time_s=best_path.time,
        safety_score=1.0 - (best_path.hazard_exposure / best_path.max_hazard),
        alternative_paths=paths[1:3]
    )
```

### Route Safety Score

```
safety_score = 1.0 - (total_hazard_exposure / route_length)
```

A route with score 1.0 is completely free of any hazard. A route with score 0.0 is maximally hazardous.

### Dynamic Rerouting Trigger

```python
def on_graph_state_changed(event: GraphStateEvent):
    for active_session in active_evacuation_sessions:
        if event.affects_path(active_session.current_route):
            new_route = calculate_evacuation_route(
                graph=current_digital_twin,
                start_node=active_session.last_known_node
            )
            if new_route != active_session.current_route:
                send_route_update(active_session.user_id, new_route)
```

### Instruction Generation

Raw path nodes are translated to human-readable step-by-step instructions:

```
Node sequence:
  Room 201 → Corridor A → Junction J1 → Corridor B → Staircase B → Exit B → Assembly Ground B

Generated instructions:
  1. Leave Room 201 through the main door.
  2. Turn RIGHT into Corridor A.
  3. At junction J1, turn LEFT into Corridor B.
  4. Proceed to Staircase B and descend to Ground Floor.
  5. Exit through the West Exit (Exit B).
  6. Proceed straight ahead to Assembly Ground B.
```

---

## 6. Incident State Machine

### States

```
                        ┌──────────┐
               ┌───────▶│ REPORTED │
               │        └────┬─────┘
          (duplicate)        │ admin/IoT confirms
               │             ▼
               │        ┌────────────────┐
               │        │ UNDER_VERIFIC. │
               │        └────┬───────────┘
               │             │
               ├─────────────┤ rejected
               │             │ confirmed
               │             ▼
               │        ┌──────────┐
               │        │ CONFIRMED│
               │        └────┬─────┘
               │             │ evacuation triggered
               │             ▼
               │        ┌──────────┐
               │        │  ACTIVE  │◀──── conditions change
               │        └────┬─────┘       (recalculate routes)
               │             │ hazard controlled
               │             ▼
               │        ┌──────────────┐
               │        │  CONTROLLED  │
               │        └──────┬───────┘
               │               │ all clear
               │               ▼
               │        ┌──────────┐
               └────────│ RESOLVED │
                        └──────────┘
```

### Incident Object

```json
{
  "incident_id": "inc_042",
  "building_id": "bldg_001",
  "type": "FIRE",
  "severity": "HIGH",
  "origin_node": "n_17",
  "affected_nodes": ["n_17", "n_18", "e_42"],
  "state": "ACTIVE",
  "sources": [
    { "type": "IOT_SENSOR", "sensor_id": "sensor_smoke_204", "confidence": 0.92 },
    { "type": "USER_REPORT", "user_id": "usr_123", "confidence": 0.7 }
  ],
  "combined_confidence": 0.95,
  "reported_at": "2026-09-16T14:22:55Z",
  "confirmed_at": "2026-09-16T14:23:10Z",
  "verified_by": "admin_007",
  "audit_log": [...]
}
```

### Incident Types

```
FIRE | SMOKE | GAS_LEAK | FLOODING | STRUCTURAL_DAMAGE |
BLOCKED_CORRIDOR | BLOCKED_STAIRCASE | BLOCKED_EXIT |
ELECTRICAL_HAZARD | MEDICAL_EMERGENCY
```

### Confidence Fusion

Multiple sources combine to raise confidence:

```python
def fuse_confidence(sources: list[IncidentSource]) -> float:
    # Noisy-OR fusion: P(at least one correct) = 1 - Π(1 - p_i)
    p_false = 1.0
    for source in sources:
        p_false *= (1.0 - source.confidence)
    return 1.0 - p_false
```

Example:
- Smoke sensor confidence: 0.8
- Temperature sensor confidence: 0.75
- User report confidence: 0.6
- Fused: `1 - (0.2 × 0.25 × 0.4)` = **0.98**

---

## 7. IoT Integration

### Architecture

```
ESP32 Hardware                MQTT Broker           Backend
   │                         (Mosquitto)              │
   │  publish(topic, payload)     │                   │
   │ ────────────────────────────▶│                   │
   │                              │  subscribe(topic) │
   │                              │ ─────────────────▶│
   │                              │   deliver payload  │
   │                              │ ─────────────────▶│
   │                              │                   │
   │                              │           ┌───────▼──────┐
   │                              │           │  MQTT Handler │
   │                              │           │  normalise    │
   │                              │           │  & validate   │
   │                              │           └───────┬───────┘
   │                              │                   │
   │                              │           ┌───────▼──────────┐
   │                              │           │  Digital Twin     │
   │                              │           │  State Update     │
   │                              │           └──────────────────┘
```

### MQTT Topic Structure

```
resq/{building_id}/sensors/{sensor_id}/telemetry
resq/{building_id}/sensors/{sensor_id}/alert
resq/{building_id}/commands/{sensor_id}
```

Examples:
```
resq/bldg_001/sensors/sensor_smoke_204/telemetry
resq/bldg_001/sensors/sensor_temp_204/alert
```

### Sensor Payload Format

```json
{
  "sensor_id": "sensor_smoke_204",
  "building_id": "bldg_001",
  "node_id": "n_17",
  "sensor_type": "SMOKE",
  "timestamp": "2026-09-16T14:22:55.123Z",
  "value": 0.87,
  "unit": "normalized",
  "alert": true,
  "alert_threshold": 0.7,
  "battery": 0.95
}
```

### Sensor Types

| Type | Detects | Threshold |
|---|---|---|
| `SMOKE` | Smoke particles (PPM normalised) | > 0.7 → alert |
| `TEMPERATURE` | Temperature anomaly | > 60°C → alert |
| `GAS` | CO/LPG/methane concentration | > 0.6 → alert |
| `MOTION` | PIR motion (occupancy hint) | binary |
| `WATER_LEVEL` | Flooding | > 0.5 → alert |
| `DOOR` | Door open/closed | binary |

### Sensor Fusion (Server-Side)

```python
def evaluate_fire_evidence(node_id: str) -> float:
    smoke = latest_reading('SMOKE', node_id)
    temp  = latest_reading('TEMPERATURE', node_id)

    if smoke is None and temp is None:
        return 0.0

    # Both sensors trigger → high confidence
    if smoke and smoke.alert and temp and temp.alert:
        return 0.92

    # Only smoke → moderate confidence
    if smoke and smoke.alert:
        return 0.65

    # Only temperature → lower confidence
    if temp and temp.alert:
        return 0.45

    return 0.0
```

---

## 8. Real-Time Communication

### WebSocket Architecture

```
Client                     FastAPI WebSocket Server
  │                                   │
  │  WS connect /ws/{building_id}     │
  │ ─────────────────────────────────▶│
  │                                   │
  │  ◀──────── {type: "CONNECTED"}   │
  │                                   │
  │     ... waiting ...               │
  │                                   │
  │  ◀── {type: "INCIDENT_CREATED"}  │   ← fire detected
  │  ◀── {type: "GRAPH_UPDATED"}     │   ← DT state changed
  │  ◀── {type: "ROUTE_UPDATED"}     │   ← user route changed
  │  ◀── {type: "INCIDENT_RESOLVED"} │   ← all clear
```

### WebSocket Event Types

| Event | Direction | Payload |
|---|---|---|
| `CONNECTED` | Server→Client | session info |
| `INCIDENT_CREATED` | Server→Client | incident object |
| `INCIDENT_UPDATED` | Server→Client | incident + new state |
| `GRAPH_UPDATED` | Server→Client | changed nodes/edges |
| `ROUTE_UPDATED` | Server→Client | new route + instructions |
| `EVACUATION_ALERT` | Server→Client | full alert payload |
| `SENSOR_ALERT` | Server→Client | sensor reading |
| `USER_REPORT` | Client→Server | incident report |
| `LOCATION_UPDATE` | Client→Server | user zone |
| `IM_SAFE` | Client→Server | evacuation complete |

### Connection Groups

```
WebSocket connections are grouped by building:
  building_connections["bldg_001"] = {ws1, ws2, ws3, ...}

Admin connections are separate:
  admin_connections = {ws_admin1, ws_admin2, ...}
```

When an event occurs in building `bldg_001`, only clients in that group receive the broadcast.

---

## 9. Multi-Channel Alert System

### Channel Priority

```
1. FCM Push Notification    ← internet available (primary)
2. Local WebSocket          ← app open + local Wi-Fi
3. BLE Beacon Broadcast     ← fallback, OS-dependent
4. Cached local state       ← fully offline
```

### Channel 1 — FCM Push Notification

```
Emergency Backend ──HTTP──▶ Google FCM ──▶ User Phone
```

Payload:
```json
{
  "title": "🚨 FIRE ALERT – Engineering Block A",
  "body": "Fire detected in Lab 204, Floor 2. Evacuate immediately.",
  "data": {
    "incident_id": "inc_042",
    "type": "FIRE",
    "severity": "HIGH",
    "origin_node": "n_17",
    "action": "EVACUATE"
  }
}
```

### Channel 2 — Local Wi-Fi WebSocket

```
Local Edge Server ──WS──▶ App (local network)
```

When internet is down, the local server (Raspberry Pi / laptop) continues broadcasting emergency state over building Wi-Fi via WebSocket. The app processes these updates identically to cloud WebSocket messages.

**Key limitation documented**: The app must be open or in recent background for local WS to work. Local Wi-Fi cannot wake up a fully terminated app.

### Channel 3 — BLE Beacon

```
BLE Emergency Beacon ──BLE ADV──▶ App (nearby)
```

BLE advertisement payload:
```
Service UUID: ResQ Emergency Service (custom)
Manufacturer Data: {
  incident_type: 0x01,  // FIRE
  building_id:   0x001,
  floor:         0x02,
  severity:      0x03   // HIGH
}
```

**Key limitation documented**: iOS/Android background BLE scanning is restricted. BLE is a discovery mechanism, not a guaranteed notification channel.

### Channel 4 — Offline Cached State

The app caches an **Emergency Package** per building:

```json
{
  "building_id": "bldg_001",
  "cached_at": "2026-09-16T13:00:00Z",
  "graph": { ... full building graph ... },
  "exits": [...],
  "assembly_points": [...],
  "emergency_contacts": [...],
  "instructions": { "FIRE": "...", "GAS_LEAK": "...", ... }
}
```

When fully offline, the app can:
- Display the cached building map
- Show last-known emergency state
- Calculate routes locally using cached graph
- Provide static emergency instructions

---

## 10. Offline-First Strategy

### App Local Cache

| Data | Cache Strategy | Update Frequency |
|---|---|---|
| Building graph | Persistent (SQLite) | On connect + daily |
| Node/edge state | In-memory + disk | Real-time updates |
| Evacuation instructions | Persistent | On app update |
| Last known emergency state | Persistent | Every state change |
| My evacuation route | In-memory | Real-time |

### State Update Delta Protocol

Instead of sending the entire building graph, the server sends minimal deltas:

```json
{
  "type": "GRAPH_DELTA",
  "timestamp": "2026-09-16T14:23:05Z",
  "changes": [
    { "node_id": "n_18", "status": "DANGER", "hazard_level": 0.8 },
    { "edge_id": "e_42", "blocked": true },
    { "node_id": "n_07", "status": "BLOCKED" }
  ]
}
```

This minimises bandwidth and works on slow/congested local networks.

### Local Route Calculation

```dart
// Flutter — local Dijkstra on cached graph
final localGraph = await BuildingCache.loadGraph(buildingId);
localGraph.applyDelta(lastReceivedDelta);
final route = DijkstraRouter.calculate(localGraph, myNode, exits);
```

---

## 11. Communication Resilience

### Test Cases

| Scenario | System Behaviour |
|---|---|
| Internet ✅, Wi-Fi ✅ | FCM push + WebSocket (cloud) |
| Internet ❌, Wi-Fi ✅ | Local WebSocket (edge server) + cached graph |
| Internet ❌, Wi-Fi ❌ | BLE beacon + fully cached local route |
| All channels ❌ | Static cached emergency instructions |

### Connectivity Detection (App)

```dart
class ConnectivityManager {
  Stream<ConnectivityMode> get mode async* {
    final internet = await _checkInternet();
    final localServer = await _pingLocalServer();
    final ble = await _checkBLE();

    if (internet) yield ConnectivityMode.FULL;
    else if (localServer) yield ConnectivityMode.LOCAL_ONLY;
    else if (ble) yield ConnectivityMode.BLE_ONLY;
    else yield ConnectivityMode.OFFLINE;
  }
}
```

### Resilience Architecture Diagram

```
                    EMERGENCY BACKEND (Cloud)
                           │
              ┌────────────┴────────────┐
              │  Internet available?   │
              └─────────┬──────────────┘
                 YES ───┘└─── NO
                  │              │
                  ▼              ▼
              FCM Push      Local Edge Server
                  │         (Raspberry Pi)
                  │              │
              ┌───▼──────────────▼────┐
              │    Building Wi-Fi     │
              └───────────┬───────────┘
                          │
               ┌──────────┴──────────┐
               │  Wi-Fi available?   │
               └──────┬──────────────┘
                NO ───┘└─── YES
                 │               │
                 ▼               ▼
            BLE Beacon     WS over LAN
                 │
                 ▼
           Cached Data
```

---

## 12. Authentication and Security

### JWT Auth Flow

```
POST /auth/login
  → verify credentials
  → return {access_token, refresh_token}

All protected endpoints:
  → Authorization: Bearer <access_token>

Token payload:
  {
    "sub": "usr_123",
    "role": "USER" | "ADMIN" | "SECURITY" | "IOT_DEVICE",
    "building_id": "bldg_001",
    "exp": 1758000000
  }
```

### Roles

| Role | Permissions |
|---|---|
| `USER` | View alerts, report incidents, view routes, mark safe |
| `SECURITY` | All USER + verify incidents, mark paths blocked |
| `ADMIN` | All SECURITY + manage buildings, run simulations, resolve incidents |
| `IOT_DEVICE` | Publish sensor readings only |

### Security Considerations

- All API endpoints require authentication (except public building info)
- IoT devices use separate device tokens (not user JWTs)
- Sensor readings are validated (range checks, device whitelisting)
- Users cannot directly mark official paths blocked — only admin/security can
- Emergency state changes are immutably audit-logged
- Reports are rate-limited to prevent spam

### Audit Log

Every state-changing action is logged:

```json
{
  "log_id": "log_8921",
  "timestamp": "2026-09-16T14:23:01Z",
  "actor_type": "IOT_SENSOR",
  "actor_id": "sensor_smoke_204",
  "action": "SENSOR_ALERT",
  "building_id": "bldg_001",
  "details": { "value": 0.87, "node_id": "n_17" }
}

{
  "log_id": "log_8922",
  "timestamp": "2026-09-16T14:23:10Z",
  "actor_type": "ADMIN",
  "actor_id": "admin_007",
  "action": "INCIDENT_CONFIRMED",
  "building_id": "bldg_001",
  "details": { "incident_id": "inc_042" }
}
```

---

## 13. Admin Dashboard

### Pages

| Page | Description |
|---|---|
| **Dashboard** | Live overview — active incidents, sensor status, evacuation progress |
| **Building Map** | Interactive building graph with live node/edge status overlays |
| **Incidents** | Incident list with verification workflow |
| **Sensors** | Real-time sensor readings and alert history |
| **Simulation** | Inject test events — fire in any node, block any path, test rerouting |
| **Users** | Evacuation status tracking — who has marked safe |
| **Audit Log** | Immutable log of all system events |

### Simulation Panel

The simulation panel is critical for demonstration:

```
┌─────────────────────────────────────────┐
│          SIMULATION PANEL               │
├─────────────────────────────────────────┤
│ Disaster Type:  [▼ FIRE           ]     │
│ Location:       [▼ Lab 204 (n_17) ]     │
│ Severity:       [▼ HIGH           ]     │
│                                         │
│ [▶ TRIGGER EVENT]                       │
├─────────────────────────────────────────┤
│ Quick Actions:                          │
│ [Block Corridor A] [Block Staircase A]  │
│ [Smoke in Corridor B] [Close Exit A]    │
├─────────────────────────────────────────┤
│ Scenario:                               │
│ [▶ Run Full Demo Scenario]              │
│  Phase 1: Fire in Lab 204               │
│  Phase 2: Smoke in Corridor A (60s)     │
│  Phase 3: Rerouting + Notifications     │
└─────────────────────────────────────────┘
```

---

## 14. Mobile Application

### Screens

#### Home Screen
- Current building status badge (SAFE / ALERT / EMERGENCY)
- Active incidents count
- Report Emergency button (prominent)
- Network/connectivity indicator

#### Emergency Alert Screen
- Alert type (FIRE / GAS / FLOOD etc.)
- Location description ("Lab 204, Floor 2")
- Severity badge
- Timestamp
- START EVACUATION button

#### Evacuation Map Screen
- 2D building floor plan with node overlay
- User's current zone (highlighted)
- Danger zones (red overlay)
- Blocked paths (strikethrough)
- Safe exit (green marker)
- Recommended route (animated path)

#### Evacuation Steps Screen
- Step-by-step instructions
- Current step highlighted
- Progress indicator
- ROUTE CHANGED notification overlay

#### Report Incident Screen
- Incident type picker
- Location picker (floor + room)
- Description text field
- Photo attachment (optional)
- Submit button

#### I'm Safe Screen
- Single prominent "I'M SAFE" button
- Confirms arrival at assembly point
- Shows assembly point info

### Offline Behaviour

```
┌─────────────────────────────────────────┐
│  ⚠ OFFLINE MODE                         │
│  Using cached building data            │
│  Last updated: 14:22:55                │
│                                         │
│  Last known emergency:                 │
│  🔴 FIRE — Lab 204                     │
│                                         │
│  Recommended route (cached):           │
│  Room 201 → Corridor B → Exit B        │
│                                         │
│  [Recalculate with cached data]        │
└─────────────────────────────────────────┘
```

---

## 15. Database Schema

### Tables

```sql
-- Users
CREATE TABLE users (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(128) NOT NULL,
    email       VARCHAR(256) UNIQUE NOT NULL,
    password_hash VARCHAR(256) NOT NULL,
    role        VARCHAR(32) NOT NULL DEFAULT 'USER',
    building_id UUID REFERENCES buildings(id),
    fcm_token   VARCHAR(512),
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Buildings
CREATE TABLE buildings (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(256) NOT NULL,
    description TEXT,
    floors      INT NOT NULL DEFAULT 1,
    graph_json  JSONB,          -- full building graph
    state_json  JSONB,          -- current DT state
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Incidents
CREATE TABLE incidents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    building_id UUID REFERENCES buildings(id),
    type        VARCHAR(64) NOT NULL,
    severity    VARCHAR(32) NOT NULL,
    state       VARCHAR(32) NOT NULL DEFAULT 'REPORTED',
    origin_node VARCHAR(64),
    affected_nodes JSONB,
    affected_edges JSONB,
    confidence  FLOAT DEFAULT 0.0,
    reported_by UUID REFERENCES users(id),
    verified_by UUID REFERENCES users(id),
    description TEXT,
    reported_at TIMESTAMPTZ DEFAULT NOW(),
    confirmed_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ
);

-- Sensor Readings
CREATE TABLE sensor_readings (
    id          BIGSERIAL PRIMARY KEY,
    sensor_id   VARCHAR(128) NOT NULL,
    building_id UUID REFERENCES buildings(id),
    node_id     VARCHAR(64),
    sensor_type VARCHAR(32),
    value       FLOAT,
    alert       BOOLEAN DEFAULT FALSE,
    timestamp   TIMESTAMPTZ DEFAULT NOW()
);

-- Audit Log
CREATE TABLE audit_logs (
    id          BIGSERIAL PRIMARY KEY,
    timestamp   TIMESTAMPTZ DEFAULT NOW(),
    actor_type  VARCHAR(32),
    actor_id    VARCHAR(128),
    action      VARCHAR(128),
    building_id UUID REFERENCES buildings(id),
    incident_id UUID REFERENCES incidents(id),
    details     JSONB
);

-- Evacuation Sessions
CREATE TABLE evacuation_sessions (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID REFERENCES users(id),
    incident_id  UUID REFERENCES incidents(id),
    building_id  UUID REFERENCES buildings(id),
    start_node   VARCHAR(64),
    current_node VARCHAR(64),
    target_node  VARCHAR(64),
    route_json   JSONB,
    status       VARCHAR(32) DEFAULT 'EVACUATING',
    started_at   TIMESTAMPTZ DEFAULT NOW(),
    safe_at      TIMESTAMPTZ
);
```

---

## 16. API Reference

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/register` | Register user |
| POST | `/auth/login` | Login, get JWT |
| POST | `/auth/refresh` | Refresh token |
| GET  | `/auth/me` | Current user profile |

### Buildings

| Method | Endpoint | Description |
|---|---|---|
| GET  | `/buildings/` | List all buildings |
| GET  | `/buildings/{id}` | Building details |
| GET  | `/buildings/{id}/graph` | Full building graph |
| GET  | `/buildings/{id}/state` | Current DT state |
| GET  | `/buildings/{id}/cache` | Offline emergency package |
| POST | `/buildings/` | Create building (admin) |

### Incidents

| Method | Endpoint | Description |
|---|---|---|
| GET  | `/incidents/` | List incidents (filtered) |
| GET  | `/incidents/{id}` | Incident detail |
| POST | `/incidents/report` | User reports incident |
| POST | `/incidents/{id}/verify` | Admin verifies |
| POST | `/incidents/{id}/confirm` | Admin confirms |
| POST | `/incidents/{id}/reject` | Admin rejects |
| POST | `/incidents/{id}/resolve` | Admin resolves |
| POST | `/incidents/{id}/block-path` | Admin marks path blocked |

### Routing

| Method | Endpoint | Description |
|---|---|---|
| GET  | `/routing/evacuate` | Calculate evacuation route |
| GET  | `/routing/all-exits/{building_id}` | All exit statuses |
| POST | `/routing/session` | Start evacuation session |
| PUT  | `/routing/session/{id}/location` | Update user location |
| POST | `/routing/session/{id}/safe` | Mark user safe |

### Sensors

| Method | Endpoint | Description |
|---|---|---|
| GET  | `/sensors/{building_id}` | All sensor statuses |
| POST | `/sensors/reading` | Submit reading (IoT device) |
| GET  | `/sensors/{sensor_id}/history` | Reading history |

### WebSocket

```
WS /ws/{building_id}?token=<jwt>      ← user/admin connection
WS /ws/admin/{building_id}?token=<jwt> ← admin-only channel
```

---

## 17. IoT Simulator

The simulator replaces real ESP32 hardware for development and demo:

```python
# iot-simulator/simulator.py

scenarios = {
    "fire_lab204": [
        # t=0: smoke detected
        SensorEvent("sensor_smoke_204", "SMOKE", 0.85, alert=True),
        SensorEvent("sensor_temp_204", "TEMPERATURE", 72.0, alert=True),
        # t=30: motion in lab (people still inside)
        SensorEvent("sensor_motion_204", "MOTION", 1.0),
        # t=60: smoke spreads to Corridor A
        SensorEvent("sensor_smoke_corridorA", "SMOKE", 0.78, alert=True),
    ]
}
```

Scenarios can be triggered from the admin dashboard simulation panel.

---

## 18. Deployment

### Docker Compose (Local Development)

```yaml
services:
  db:        PostgreSQL 15
  mosquitto: MQTT broker
  backend:   FastAPI (uvicorn)
  dashboard: React (Vite dev server)
```

### Local Edge Server Mode

The backend is designed to run identically on:
- Cloud (full internet mode)
- Raspberry Pi / laptop (local Wi-Fi mode)

Switch mode via environment variable:
```
RESQ_MODE=cloud   # uses FCM, cloud DB
RESQ_MODE=local   # uses local WS only, local SQLite
```

---

## 19. Testing and Evaluation

### Functional Tests

| Test | Expected Result |
|---|---|
| Smoke sensor triggers → incident created | ✓ |
| Admin verifies → CONFIRMED state | ✓ |
| Route calculated avoids danger node | ✓ |
| Corridor blocked → route recalculated | ✓ |
| User marks safe → dashboard updates | ✓ |
| Internet offline → local WS continues | ✓ |

### Performance Metrics

| Metric | Target |
|---|---|
| Sensor → incident creation latency | < 500ms |
| Incident → WebSocket broadcast | < 200ms |
| Route calculation time | < 100ms |
| Route recalculation on blockage | < 150ms |
| FCM notification delivery | < 3s (network-dependent) |

### Research Evaluation

| Comparison | Measure |
|---|---|
| Static vs. Dynamic routing | Hazard exposure score |
| Internet vs. local Wi-Fi | Notification latency |
| Full network vs. offline | Route quality degradation |
| Single sensor vs. fused | False alarm rate |

---

## 20. Limitations and Future Work

### Known Limitations

- GPS is unusable for indoor room-level positioning; zone estimation only
- Local Wi-Fi WebSocket cannot wake a terminated app
- BLE background scanning is OS-restricted
- Single IoT sensor has high false-alarm risk (mitigated by fusion)
- User-selected location is approximate

### Future Work

- BLE indoor localisation (iBeacon / Eddystone)
- Wi-Fi RTT / RSSI-based positioning
- CCTV crowd occupancy estimation
- Fire spread modelling (cellular automata)
- Wearable integration
- Voice navigation
- Multi-building campus routing
- Emergency responder interface
- Integration with official disaster warning systems (CAP protocol)
