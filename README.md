# ResQ — Smart Building Digital Twin

ResQ is a FastAPI and React system for building incident reporting, a shared building digital twin, hazard-aware routing, occupancy estimates, and evacuation monitoring. The current room and corridor counts are estimates or demo inputs; PIR activity sensors are not treated as accurate head counters.

## Run locally (macOS)

Prerequisites: Python 3.11+, Node 20+, PostgreSQL 15+, and (for sensor simulation) Mosquitto.

1. Start PostgreSQL and create a database/user named in `DATABASE_URL`.
2. Configure backend environment values. Copy `backend/.env.example` to `backend/.env`, then set a working database URL and a fresh random `SECRET_KEY` (for example, `openssl rand -hex 32`). Set `BOOTSTRAP_ADMIN_EMAIL` and a unique `BOOTSTRAP_ADMIN_PASSWORD` of at least 12 characters to create the first administrator. Never use the example values as credentials.
3. Start backend:

   ```bash
   cd backend
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

4. In another terminal start the dashboard:

   ```bash
   cd admin-dashboard
   npm install
   npm run dev -- --host 0.0.0.0
   ```

Open `http://localhost:5173`; API docs are at `http://localhost:8000/docs`. The backend seeds the `bldg_001` demo building and starter occupancy estimates. Admin credentials come only from the bootstrap environment settings; there are no default credentials.

For testing on phones on the same Wi-Fi, use the computer's LAN IP address for the dashboard and API, and set `CORS_ORIGINS` to the dashboard origin. The browser API client derives its API/WebSocket host from the page unless `VITE_API_URL` / `VITE_WS_URL` are explicitly set. The firewall must allow the selected ports.

See [`docs/OPERATIONS.md`](docs/OPERATIONS.md) for the full same-Wi-Fi setup, key rotation process, rate-limit scope, drill behavior, and operator reports.

## Three-phone demo

1. Log in to the dashboard as the bootstrap administrator. Keep `bldg_001` selected.
2. In **Occupancy**, set Room 201 maximum capacity to 35 and current estimated occupancy to 30. Connect three phones/browser profiles and register three occupant accounts into `bldg_001`; each account must use a unique email and a password of at least 12 characters. If an account is to appear in Room 201, select Room 201 as its current zone.
3. From **Simulation** (or the sensor simulator), raise and confirm an incident affecting Room 201. The allocation includes the three registered users and the remaining estimated occupants (27 in this scenario).
4. The admin **Occupancy & Routes** view shows the batch assignment. Each authenticated occupant sees only their own route, exit, assembly point and instructions. With three safe, feasible exits the optimizer spreads the first connected users over distinct routes where practical; this is an outcome of route costs/capacity, not a fixed Phone A/B/C mapping.
5. Block a connector or change its hazard state in the incident/map controls. The backend creates a new assignment version, invalidates unsafe paths immediately, persists the updated route, and sends it to connected clients. Use **I’m Safe** on a phone to report completion.

The allocator uses Dijkstra to generate a shortest safe candidate to each available assembly point, then a deterministic centralized greedy load-balancer scores travel time plus projected throughput clearance and route load. Shared nodes, links, exits and assembly points constrain the batch. This is pragmatic for the demo building; it is not a globally optimal multi-commodity flow solver. Existing routes are preferred while feasible and an alternate exit is preferred for connected users where feasible. Safety and feasibility override route diversity. Planning throughput is modeled over a configurable horizon (default 10 minutes); instantaneous occupancy and throughput are separate values.

## Occupancy, sensors, and API

Room occupancy has independent configured capacity, current estimate, source (`ADMIN_ESTIMATE`, `SIMULATION`, or `SENSOR_ACTIVITY`) and update time. The dashboard exposes room estimates and shared link capacities/throughputs. Sensor-derived activity can be used as a presence signal, but the system does not claim an accurate headcount without a suitable counting sensor.

Useful endpoints (all protected routes require an authenticated bearer token unless documented otherwise):

- `POST /auth/login`, `POST /auth/register`, `POST /auth/logout`, `GET /auth/me`
- `GET /occupancy/{building_id}`; administrators can update `PUT /occupancy/{building_id}/{node_id}` and link limits at `PUT /occupancy/{building_id}/links/{edge_id}`
- `POST /routing/allocate` (administrator); `GET /routing/allocation/{incident_id}` (administrator)
- `GET /routing/assignment` and `POST /routing/assignment/safe` (each occupant sees/updates their own assignment)
- `POST /incidents/{incident_id}/confirm`, `POST /sensors/simulate`
- `WS /ws/{building_id}?token=<access-token>` for building-scoped live updates

`IOT_API_KEY` can authorize trusted sensor ingestion. Otherwise a staff access token is required. Never put an admin token or IoT key in a phone bundle or public frontend. WebSocket connections validate JWT, revocation, active user, role and building membership. Client location updates are validated against that building's graph and saved to the user record.

## Compose and remote deployment

`docker-compose.yml` runs PostgreSQL, Mosquitto, backend and Vite for development. It requires a root `.env` with `POSTGRES_PASSWORD`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `SECRET_KEY`, `BOOTSTRAP_ADMIN_EMAIL`, and `BOOTSTRAP_ADMIN_PASSWORD`; keep that file out of version control. Set `CORS_ORIGINS` to the exact dashboard origins. Use a stable PostgreSQL volume and backups for persistent accounts, building state, incidents and allocations.

For internet access, deploy the backend and database on a server/container platform with a persistent managed PostgreSQL database; expose the dashboard and API through HTTPS/WSS reverse proxy or configure `VITE_API_URL` and `VITE_WS_URL` to public TLS endpoints. Set CORS to the dashboard origin, strong unique environment secrets, and production `DEBUG=false`. Keep the database and MQTT broker private; only expose HTTPS dashboard/API and the WebSocket upgrade path. Use a process manager/health checks, database backups, and schema migration planning before production. The current application creates new tables on startup; production upgrades that alter existing columns should use a migration tool. No public service has been deployed by this repository change: hosting requires your provider account, domain and deployment secrets.

## Project layout

- `backend/app`: FastAPI API, SQLAlchemy models, authentication, digital twin, routing and centralized allocation
- `admin-dashboard`: React/Vite admin and occupant experiences
- `iot-simulator`: MQTT/HTTP demo sensor simulator
- `docs/TECHNICAL_DOC.md`: existing technical notes
- `docs/OPERATIONS.md`: same-Wi-Fi device setup, key rotation, rate limits, audit and drill guidance
