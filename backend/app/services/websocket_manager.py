"""
WebSocket Manager
=================
Manages all WebSocket connections, grouped by building.
Broadcasts real-time events to connected clients.
"""
from __future__ import annotations
import json
import asyncio
from datetime import datetime, timezone
from typing import Optional
from fastapi import WebSocket


class ConnectionManager:
    """
    Tracks all active WebSocket connections.
    Supports per-building and admin broadcasts.
    """

    def __init__(self):
        # building_id → set of (websocket, user_id, role)
        self._building_connections: dict[str, list[dict]] = {}
        # admin connections (all buildings)
        self._admin_connections: list[dict] = []

    async def connect(
        self,
        websocket: WebSocket,
        building_id: str,
        user_id: str,
        role: str = "USER",
    ) -> None:
        await websocket.accept()
        conn = {"ws": websocket, "user_id": user_id, "role": role, "building_id": building_id}

        if building_id not in self._building_connections:
            self._building_connections[building_id] = []
        self._building_connections[building_id].append(conn)

        if role in ("ADMIN", "SECURITY"):
            self._admin_connections.append(conn)

        await self._send_to(websocket, {
            "type": "CONNECTED",
            "building_id": building_id,
            "user_id": user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def disconnect(self, websocket: WebSocket, building_id: str) -> None:
        if building_id in self._building_connections:
            self._building_connections[building_id] = [
                c for c in self._building_connections[building_id]
                if c["ws"] is not websocket
            ]
        self._admin_connections = [
            c for c in self._admin_connections if c["ws"] is not websocket
        ]

    async def broadcast_to_building(self, building_id: str, message: dict) -> None:
        """Send message to all clients connected to a building."""
        message["timestamp"] = datetime.now(timezone.utc).isoformat()
        conns = self._building_connections.get(building_id, [])
        dead = []
        for conn in conns:
            try:
                await self._send_to(conn["ws"], message)
            except Exception:
                dead.append(conn)
        # Clean up dead connections
        for d in dead:
            self._building_connections[building_id] = [
                c for c in self._building_connections[building_id] if c is not d
            ]

    async def broadcast_to_admins(self, message: dict) -> None:
        """Send message to all admin/security connections."""
        message["timestamp"] = datetime.now(timezone.utc).isoformat()
        dead = []
        for conn in self._admin_connections:
            try:
                await self._send_to(conn["ws"], message)
            except Exception:
                dead.append(conn)
        for d in dead:
            self._admin_connections = [c for c in self._admin_connections if c is not d]

    async def send_to_user(self, building_id: str, user_id: str, message: dict) -> None:
        """Send message to a specific user."""
        message["timestamp"] = datetime.now(timezone.utc).isoformat()
        for conn in self._building_connections.get(building_id, []):
            if conn["user_id"] == user_id:
                try:
                    await self._send_to(conn["ws"], message)
                except Exception:
                    pass

    async def broadcast_evacuation_alert(self, building_id: str, incident: dict) -> None:
        """Broadcast full evacuation alert to all building occupants."""
        await self.broadcast_to_building(building_id, {
            "type": "EVACUATION_ALERT",
            "incident": incident,
            "message": f"🚨 EMERGENCY: {incident.get('type', 'EMERGENCY')} detected at {incident.get('location_description', 'unknown location')}. Evacuate immediately.",
        })

    async def broadcast_graph_update(self, building_id: str, changes: list[dict]) -> None:
        """Broadcast Digital Twin graph state changes."""
        await self.broadcast_to_building(building_id, {
            "type": "GRAPH_UPDATED",
            "building_id": building_id,
            "changes": changes,
        })

    async def broadcast_route_update(
        self,
        building_id: str,
        user_id: str,
        new_route: dict,
        reason: str,
    ) -> None:
        """Send route recalculation to a specific user."""
        await self.send_to_user(building_id, user_id, {
            "type": "ROUTE_UPDATED",
            "reason": reason,
            "route": new_route,
            "message": f"⚠️ Route changed: {reason}",
        })

    def get_connected_users(self, building_id: str) -> list[str]:
        return [c["user_id"] for c in self._building_connections.get(building_id, [])]

    def get_connected_occupant_user_ids(self, building_id: str) -> set[str]:
        """Distinct occupants with a live authenticated browser/WebSocket session."""
        return {
            c["user_id"] for c in self._building_connections.get(building_id, [])
            if c["role"] in ("USER", "OCCUPANT")
        }

    def get_connected_occupant_user_ids(self, building_id: str) -> set[str]:
        """Distinct occupants with a live authenticated browser/WebSocket session."""
        return {
            c["user_id"] for c in self._building_connections.get(building_id, [])
            if c["role"] in ("USER", "OCCUPANT")
        }

    def connection_count(self, building_id: str) -> int:
        return len(self._building_connections.get(building_id, []))

    @staticmethod
    async def _send_to(websocket: WebSocket, message: dict) -> None:
        await websocket.send_text(json.dumps(message))


# Global instance
ws_manager = ConnectionManager()
