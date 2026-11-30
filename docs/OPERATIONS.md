# ResQ operations guide

## Same-Wi-Fi device demo

Run the API and dashboard on one computer connected to the same Wi-Fi as the phones. The API must listen on `0.0.0.0:8000` and Vite on `0.0.0.0:5173` (the Compose setup already does this). Find the computer's private IPv4 address, such as `192.168.1.23`, then open `http://192.168.1.23:5173` on each phone. Add `http://192.168.1.23:5173` to `CORS_ORIGINS` (comma-separated if there are several LAN origins) and restart the backend. Allow inbound TCP 5173 and 8000 in the computer firewall and make sure the router does not have client/AP isolation enabled. Keep the API URL derived from the page hostname (the default); set `VITE_API_URL` and `VITE_WS_URL` only if you have a proxy or a different host.

Create a separate account for every phone. Each login gets its own JWT in that device's browser storage. Route lookup is tied to the authenticated user and their saved current room/location; the server returns that user's assignment, while an administrator creates and monitors the shared incident allocation. Thus devices share building state and route-plan updates but do not share a single user route. Register each account in the same building, choose a current zone, confirm an incident, and verify the Occupant page on each phone. A single laptop/phone hotspot can work if it allows connected clients to talk to each other. This is a local-network demo, not internet hosting; mobile browsers may treat plain HTTP as insecure, so deploy HTTPS for a production phone experience.

## Key rotation

Keep `.env` files and all real credentials outside version control. If a credential was committed or exposed, treat it as compromised and rotate it immediately.

### JWT signing key (`SECRET_KEY`)

1. Generate a new random value, for example `openssl rand -hex 32`, and update the backend environment on every instance.
2. Restart all backend instances together. ResQ currently uses one active signing key and has no previous-key verification window, so this invalidates existing access and refresh tokens; users must sign in again.
3. Confirm a new login works, then remove the old key from deployment secrets. Do not place either key in the frontend.

### IoT API key (`IOT_API_KEY`)

1. Generate a new random key and update all trusted sensor/simulator secrets and the backend environment in a coordinated maintenance window.
2. Restart the backend and sensor clients, then confirm sensor ingestion with the new key.
3. Revoke/delete the old value from all secret stores and rotate immediately if it was exposed. Current configuration supports one active IoT key, so old and new keys cannot overlap during rotation.

### Database and MQTT credentials

Change the database or broker password at the service first, update every dependent backend/simulator secret, then restart clients. For PostgreSQL, ensure the role password is changed in PostgreSQL itself, not only in the application environment. For Mosquitto, regenerate its password file before restarting the broker.

## Rate limits, audit, and reports

Login, registration, public incident reports, and simulation endpoints use per-IP in-memory sliding-window limits. The limits reset on restart and are per worker; multi-worker or multi-instance deployments should put a shared rate-limit store such as Redis at the trusted proxy/API gateway. Do not trust client-supplied forwarding headers; configure a proxy to overwrite them before using proxy-aware IP limits.

Incident lifecycle and simulation/drill actions are stored in `audit_logs`; operator users can review the audit trail and incident, evacuation, and allocation history from the dashboard. CSV reports are available from **History & Reports**. Database backups and access controls are needed to preserve and protect these records.

Training drill events are clearly labeled and audited separately from ordinary simulator events, and the report marks them as `drill`. They still affect the selected building's live digital twin and connected occupant clients, so run drills only against a dedicated test building/environment.
