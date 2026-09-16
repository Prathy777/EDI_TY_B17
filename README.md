# ResQ — Smart Building Digital Twin for Disaster Alert & Dynamic Evacuation Guidance

> **EDI Project | TY Engineering**

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 20+
- Docker + Docker Compose (optional but recommended)
- PostgreSQL 15 (if running without Docker)

---

## Option A — Docker Compose (Recommended)

```bash
# Start everything: DB + MQTT + Backend + Dashboard
docker-compose up --build
```

| Service | URL |
|---|---|
| Backend API | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |
| Admin Dashboard | http://localhost:5173 |
| MQTT Broker | localhost:1883 |

---

## Option B — Local Development

### 1. Backend

```bash
cd backend

# Copy env file
cp .env.example .env
# Edit .env — set your DATABASE_URL

# Create virtualenv
python3 -m venv venv
source venv/bin/activate

# Install
pip install -r requirements.txt

# Run
uvicorn app.main:app --reload --port 8000
```

> The backend auto-creates all tables and loads the demo building on startup.

### 2. Admin Dashboard

```bash
cd admin-dashboard
npm install
npm run dev
# Opens at http://localhost:5173
```

Default login: `admin@resq.local` / `Admin@123`  
*(Register this user via `POST /auth/register` or the login page on first run)*

### 3. IoT Simulator

```bash
cd iot-simulator
pip install -r requirements.txt
python simulator.py
```

---

## Project Structure

```
ResQ/
├── backend/               # FastAPI backend
│   ├── app/
│   │   ├── main.py        # App entry point
│   │   ├── config.py      # Settings
│   │   ├── database.py    # Async SQLAlchemy
│   │   ├── models/        # DB models
│   │   ├── routers/       # API routes
│   │   ├── services/
│   │   │   ├── digital_twin.py    # Core DT state manager
│   │   │   ├── routing_engine.py  # Dijkstra safety routing
│   │   │   ├── mqtt_service.py    # IoT + sensor fusion
│   │   │   └── websocket_manager.py
│   │   └── core/          # Auth, security
│   └── requirements.txt
├── admin-dashboard/       # React + Vite admin dashboard
│   └── src/
│       ├── pages/         # Dashboard, Incidents, Map, Sensors, Simulation
│       ├── components/    # Sidebar, Header
│       └── services/      # API + WebSocket client
├── iot-simulator/         # Python MQTT/HTTP sensor simulator
│   └── simulator.py
├── docs/
│   └── TECHNICAL_DOC.md   # Full technical documentation
├── docker-compose.yml
└── mosquitto.conf
```

---

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/login` | Login (form data) |
| GET  | `/buildings/bldg_001/state` | Live Digital Twin state |
| GET  | `/buildings/bldg_001/graph` | Full building graph |
| POST | `/incidents/report` | User reports incident |
| POST | `/incidents/{id}/confirm` | Admin confirms → alert fires |
| POST | `/sensors/simulate` | Inject test disaster event |
| GET  | `/routing/evacuate?building_id=X&start_node=Y` | Calculate evacuation route |
| WS   | `/ws/bldg_001?token=JWT` | Real-time WebSocket |

Full docs: **http://localhost:8000/docs**

---

## Demo Flow

1. Open admin dashboard → **http://localhost:5173**
2. Login with `admin@resq.local` / `Admin@123`
3. Go to **Simulation** tab
4. Click **▶ Run** on *"🔥 Fire in Lab 204"* scenario
5. Watch:
   - Dashboard shows emergency banner
   - Building Map turns red at Lab 204
   - Incidents page shows ACTIVE incident
   - Sensors tab shows alert readings
6. Then click **🚧 Block Corridor A** in Simulation
7. Routing engine recalculates — Corridor A bypassed

---

## Technical Documentation

Full system design → [`docs/TECHNICAL_DOC.md`](docs/TECHNICAL_DOC.md)

Covers: Digital Twin model, Graph routing algorithm, Incident state machine,
Sensor fusion, Multi-channel communication, Offline-first strategy, Security.
