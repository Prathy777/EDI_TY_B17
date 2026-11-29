"""
ResQ IoT Simulator
==================
Simulates ESP32 + sensor readings for development and demo.
Publishes sensor payloads to the ResQ backend via HTTP (or MQTT).
Run: python simulator.py
"""
import asyncio
import json
import time
import random
import os
import httpx
from datetime import datetime, timezone
from dataclasses import dataclass


BACKEND_URL = os.getenv("RESQ_API_URL", "http://localhost:8000")
BUILDING_ID = os.getenv("RESQ_BUILDING_ID", "bldg_001")
IOT_API_KEY = os.getenv("IOT_API_KEY", "")

# Admin credentials for simulation endpoint
ADMIN_EMAIL = os.getenv("RESQ_SIMULATOR_ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("RESQ_SIMULATOR_ADMIN_PASSWORD", "")


@dataclass
class VirtualSensor:
    sensor_id: str
    node_id: str
    sensor_type: str    # SMOKE | TEMPERATURE | GAS | MOTION | WATER_LEVEL
    normal_min: float
    normal_max: float
    alert_value: float
    alert_threshold: float
    unit: str = "normalized"

    def normal_reading(self) -> float:
        return round(random.uniform(self.normal_min, self.normal_max), 3)

    def alert_reading(self) -> float:
        return round(self.alert_value + random.uniform(0, 0.05), 3)


# ─── Define virtual sensor network ───────────────────────────────────────────
SENSORS = [
    # Lab 204 sensors
    VirtualSensor("sensor_smoke_204",  "n_lab204", "SMOKE",       0.05, 0.15, 0.88, 0.70),
    VirtualSensor("sensor_temp_204",   "n_lab204", "TEMPERATURE", 22.0, 28.0, 78.0, 60.0, "celsius"),
    VirtualSensor("sensor_motion_204", "n_lab204", "MOTION",      0.0,  0.0,  1.0,  0.5),
    # Corridor A sensor
    VirtualSensor("sensor_smoke_corrA", "n_corrA", "SMOKE",       0.02, 0.10, 0.80, 0.70),
    # Corridor B sensor
    VirtualSensor("sensor_smoke_corrB", "n_corrB", "SMOKE",       0.02, 0.08, 0.75, 0.70),
]

SENSOR_MAP = {s.sensor_id: s for s in SENSORS}

# ─── Scenarios ────────────────────────────────────────────────────────────────
SCENARIOS = {
    "fire_lab204": {
        "description": "Fire breaks out in Lab 204, then smoke spreads to Corridor A",
        "steps": [
            {"delay_s": 0,   "events": [
                {"sensor_id": "sensor_smoke_204", "alert": True},
                {"sensor_id": "sensor_temp_204",  "alert": True},
                {"sensor_id": "sensor_motion_204","alert": True},
            ]},
            {"delay_s": 30,  "events": [
                {"sensor_id": "sensor_smoke_corrA", "alert": True},
            ]},
        ],
    },
    "gas_leak": {
        "description": "Gas leak detected in Lab 204",
        "steps": [
            {"delay_s": 0,   "events": [
                {"type": "simulate", "incident_type": "GAS_LEAK", "origin_node": "n_lab204"},
            ]},
        ],
    },
}


class ResQSimulator:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=BACKEND_URL, timeout=10.0)
        self.token: str = ""
        self._normal_running = False

    async def login(self) -> bool:
        """Authenticate for incident simulation if admin credentials were configured."""
        if not ADMIN_EMAIL or not ADMIN_PASSWORD:
            return bool(IOT_API_KEY)
        try:
            resp = await self.client.post("/auth/login", data={
                "username": ADMIN_EMAIL,
                "password": ADMIN_PASSWORD,
            })
            if resp.status_code == 200:
                self.token = resp.json()["access_token"]
                print(f"✅ Authenticated as admin")
                return True
            else:
                print(f"⚠️  Admin login failed: {resp.text}")
                return bool(IOT_API_KEY)
        except Exception as e:
            print(f"❌ Cannot connect to backend: {e}")
            return False

    async def send_reading(self, sensor: VirtualSensor, alert: bool = False) -> None:
        """Send a single sensor reading to the backend."""
        value = sensor.alert_reading() if alert else sensor.normal_reading()
        payload = {
            "sensor_id": sensor.sensor_id,
            "building_id": BUILDING_ID,
            "node_id": sensor.node_id,
            "sensor_type": sensor.sensor_type,
            "value": value,
            "unit": sensor.unit,
            "alert": alert,
            "alert_threshold": sensor.alert_threshold,
            "battery": round(random.uniform(0.85, 1.0), 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        headers = {"X-ResQ-IoT-Key": IOT_API_KEY} if IOT_API_KEY else {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            resp = await self.client.post("/sensors/reading", json=payload, headers=headers)
            status = "🚨 ALERT" if alert else "📡 normal"
            print(f"  [{status}] {sensor.sensor_id}: {value:.3f} {sensor.unit} → {resp.status_code}")
        except Exception as e:
            print(f"  ❌ Failed to send reading: {e}")

    async def simulate_event(self, incident_type: str, origin_node: str, severity: str = "HIGH") -> None:
        """Trigger a simulation event via admin API."""
        if not self.token:
            print("  ❌ Incident scenarios require RESQ_SIMULATOR_ADMIN_EMAIL and RESQ_SIMULATOR_ADMIN_PASSWORD.")
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        payload = {
            "building_id": BUILDING_ID,
            "incident_type": incident_type,
            "origin_node": origin_node,
            "severity": severity,
            "auto_confirm": True,
            "description": f"[SIMULATION] {incident_type} at {origin_node}",
        }
        try:
            resp = await self.client.post("/sensors/simulate", json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                print(f"  🎬 Simulation triggered: {incident_type} → incident {data.get('incident_id', '')[:8]}…")
            else:
                print(f"  ❌ Simulation failed: {resp.text}")
        except Exception as e:
            print(f"  ❌ Simulation error: {e}")

    async def run_scenario(self, scenario_name: str) -> None:
        """Run a pre-defined disaster scenario."""
        scenario = SCENARIOS.get(scenario_name)
        if not scenario:
            print(f"❌ Unknown scenario: {scenario_name}")
            return

        print(f"\n🎬 Running scenario: {scenario_name}")
        print(f"   {scenario['description']}\n")

        start = time.time()
        for step in scenario["steps"]:
            wait = step["delay_s"] - (time.time() - start)
            if wait > 0:
                print(f"⏳ Waiting {wait:.0f}s for next phase…")
                await asyncio.sleep(wait)

            print(f"\n📌 Phase at t={step['delay_s']}s:")
            for event in step["events"]:
                if "type" in event and event["type"] == "simulate":
                    await self.simulate_event(event["incident_type"], event["origin_node"])
                else:
                    sensor = SENSOR_MAP.get(event["sensor_id"])
                    if sensor:
                        await self.send_reading(sensor, alert=event.get("alert", False))

        print(f"\n✅ Scenario '{scenario_name}' complete.")

    async def run_normal_background(self, interval_s: float = 10.0) -> None:
        """Continuously send normal sensor readings to simulate active IoT network."""
        self._normal_running = True
        print(f"📡 Background telemetry started (every {interval_s}s)…")
        while self._normal_running:
            for sensor in SENSORS:
                await self.send_reading(sensor, alert=False)
            await asyncio.sleep(interval_s)

    async def close(self):
        self._normal_running = False
        await self.client.aclose()


async def main():
    print("=" * 60)
    print("  ResQ IoT Simulator")
    print("=" * 60)
    print(f"  Backend: {BACKEND_URL}")
    print(f"  Building: {BUILDING_ID}")
    print()

    sim = ResQSimulator()
    connected = await sim.login()
    if not connected:
        print("Could not connect to backend. Make sure it is running.")
        return

    print("\nOptions:")
    print("  1. Run background normal telemetry")
    print("  2. Run 'fire_lab204' scenario")
    print("  3. Run 'gas_leak' scenario")
    print("  4. Run full demo (background + fire scenario)")
    print()
    choice = input("Select [1-4]: ").strip()

    try:
        if choice == "1":
            await sim.run_normal_background(interval_s=5.0)
        elif choice == "2":
            await sim.run_scenario("fire_lab204")
        elif choice == "3":
            await sim.run_scenario("gas_leak")
        elif choice == "4":
            bg = asyncio.create_task(sim.run_normal_background(interval_s=8.0))
            await asyncio.sleep(5)
            await sim.run_scenario("fire_lab204")
            bg.cancel()
        else:
            print("Invalid choice.")
    finally:
        await sim.close()


if __name__ == "__main__":
    asyncio.run(main())
