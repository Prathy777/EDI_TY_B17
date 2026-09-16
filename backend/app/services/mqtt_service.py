"""
MQTT Service
============
Connects to Mosquitto MQTT broker and processes IoT sensor messages.
Maps sensor readings to Digital Twin state updates.
"""
from __future__ import annotations
import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("resq.mqtt")

# Sensor type thresholds for generating alerts
SENSOR_THRESHOLDS = {
    "SMOKE": 0.70,
    "TEMPERATURE": 60.0,   # Celsius
    "GAS": 0.60,
    "WATER_LEVEL": 0.50,
}

# Sensor type → incident type mapping
SENSOR_TO_INCIDENT = {
    "SMOKE": "SMOKE",
    "TEMPERATURE": "FIRE",   # high temp alone → possible fire
    "GAS": "GAS_LEAK",
    "WATER_LEVEL": "FLOODING",
}


class SensorReading:
    def __init__(self, payload: dict):
        self.sensor_id: str = payload.get("sensor_id", "unknown")
        self.building_id: str = payload.get("building_id", "")
        self.node_id: str = payload.get("node_id", "")
        self.sensor_type: str = payload.get("sensor_type", "UNKNOWN")
        self.value: float = float(payload.get("value", 0.0))
        self.unit: str = payload.get("unit", "")
        self.alert: bool = payload.get("alert", False)
        self.alert_threshold: float = payload.get("alert_threshold", 0.0)
        self.timestamp: str = payload.get("timestamp", datetime.now(timezone.utc).isoformat())
        self.battery: float = payload.get("battery", 1.0)
        self.raw = payload

    @classmethod
    def from_mqtt_payload(cls, payload_bytes: bytes) -> Optional["SensorReading"]:
        try:
            data = json.loads(payload_bytes.decode("utf-8"))
            return cls(data)
        except Exception as e:
            logger.error(f"Failed to parse MQTT payload: {e}")
            return None

    def is_alert(self) -> bool:
        """Check if reading exceeds threshold."""
        threshold = SENSOR_THRESHOLDS.get(self.sensor_type)
        if threshold is None:
            return self.alert
        return self.value >= threshold


class MQTTService:
    """
    MQTT client for IoT sensor integration.
    Processes telemetry and forwards alerts to the Digital Twin.
    """

    def __init__(self):
        self._running = False
        self._recent_readings: dict[str, SensorReading] = {}  # sensor_id → latest reading
        self._alert_callbacks: list = []
        self._reading_callbacks: list = []

    def register_alert_callback(self, callback) -> None:
        """Register coroutine called when a sensor alert fires."""
        self._alert_callbacks.append(callback)

    def register_reading_callback(self, callback) -> None:
        """Register coroutine called for every sensor reading."""
        self._reading_callbacks.append(callback)

    async def process_reading(self, payload: dict) -> None:
        """
        Process a single sensor reading dict.
        Called both from real MQTT and from the IoT simulator HTTP endpoint.
        """
        reading = SensorReading(payload)
        self._recent_readings[reading.sensor_id] = reading

        # Notify reading listeners
        for cb in self._reading_callbacks:
            try:
                await cb(reading)
            except Exception as e:
                logger.error(f"Reading callback error: {e}")

        # Fire alert callbacks if threshold exceeded
        if reading.is_alert():
            logger.info(f"🚨 SENSOR ALERT: {reading.sensor_id} ({reading.sensor_type}) = {reading.value}")
            for cb in self._alert_callbacks:
                try:
                    await cb(reading)
                except Exception as e:
                    logger.error(f"Alert callback error: {e}")

    def fuse_node_confidence(self, node_id: str) -> tuple[float, str]:
        """
        Sensor fusion for a node.
        Returns (confidence, incident_type) based on recent readings.
        Implements Noisy-OR fusion.
        """
        node_readings = [r for r in self._recent_readings.values() if r.node_id == node_id]

        if not node_readings:
            return 0.0, "UNKNOWN"

        # Collect alert readings
        alert_readings = [r for r in node_readings if r.is_alert()]
        if not alert_readings:
            return 0.0, "UNKNOWN"

        # Assign per-sensor confidence
        confidences: dict[str, float] = {
            "SMOKE": 0.80,
            "TEMPERATURE": 0.65,
            "GAS": 0.85,
            "WATER_LEVEL": 0.75,
        }

        # Noisy-OR fusion: P(fire) = 1 - Π(1 - p_i)
        p_false = 1.0
        incident_type = "UNKNOWN"
        for r in alert_readings:
            p_i = confidences.get(r.sensor_type, 0.5)
            p_false *= (1.0 - p_i)
            # Determine most likely incident type
            if r.sensor_type in SENSOR_TO_INCIDENT:
                incident_type = SENSOR_TO_INCIDENT[r.sensor_type]

        # Upgrade to FIRE if both smoke and temperature alert
        types_alerted = {r.sensor_type for r in alert_readings}
        if "SMOKE" in types_alerted and "TEMPERATURE" in types_alerted:
            incident_type = "FIRE"

        fused_confidence = 1.0 - p_false
        return fused_confidence, incident_type

    def get_latest_reading(self, sensor_id: str) -> Optional[SensorReading]:
        return self._recent_readings.get(sensor_id)

    def get_node_readings(self, node_id: str) -> list[SensorReading]:
        return [r for r in self._recent_readings.values() if r.node_id == node_id]

    async def start(self, host: str, port: int, username: str = "", password: str = "") -> None:
        """
        Start the MQTT client and subscribe to building topics.
        Requires aiomqtt installed.
        """
        self._running = True
        try:
            import aiomqtt

            auth = None
            if username:
                auth = {"username": username, "password": password}

            logger.info(f"Connecting to MQTT broker at {host}:{port}")
            async with aiomqtt.Client(hostname=host, port=port, **({} if not auth else auth)) as client:
                # Subscribe to all building sensor topics
                await client.subscribe("resq/+/sensors/+/telemetry")
                await client.subscribe("resq/+/sensors/+/alert")
                logger.info("MQTT subscribed to resq/+/sensors/+/telemetry")

                async for message in client.messages:
                    if not self._running:
                        break
                    try:
                        payload = json.loads(message.payload.decode("utf-8"))
                        await self.process_reading(payload)
                    except Exception as e:
                        logger.error(f"MQTT message error: {e}")
        except ImportError:
            logger.warning("aiomqtt not available — MQTT disabled. Use HTTP /sensors/reading endpoint.")
        except Exception as e:
            logger.error(f"MQTT connection error: {e}")

    def stop(self) -> None:
        self._running = False


# Global MQTT service instance
mqtt_service = MQTTService()
