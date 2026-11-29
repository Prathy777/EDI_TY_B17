"""WebSocket router — real-time connection endpoint"""
import json
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, HTTPException
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.user import User, RevokedToken
from app.services.websocket_manager import ws_manager
from app.services.digital_twin import twin_registry
from app.config import settings
from jose import JWTError, jwt

router = APIRouter(tags=["websocket"])


async def _authenticate_ws(token: str) -> dict:
    """Validate JWT token for WebSocket connections."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") == "refresh" or not payload.get("jti"):
            return {}
        async with AsyncSessionLocal() as db:
            revoked = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == payload["jti"]))
            if revoked.scalar_one_or_none():
                return {}
            user_id = uuid.UUID(payload.get("sub", ""))
            result = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
            user = result.scalar_one_or_none()
            if not user:
                return {}
            payload["role"] = user.role
            payload["building_id"] = user.building_id
            payload["name"] = user.name
            return payload
    except (JWTError, ValueError):
        return {}


@router.websocket("/ws/{building_id}")
async def building_websocket(
    websocket: WebSocket,
    building_id: str,
    token: str = Query(default=""),
):
    """
    Main WebSocket endpoint for building occupants and admins.
    Clients connect here to receive real-time emergency events.
    """
    payload = await _authenticate_ws(token)
    if not payload:
        await websocket.close(code=4401, reason="Authentication required")
        return
    user_id = payload["sub"]
    role = payload["role"]
    if role not in ("ADMIN", "SECURITY") and payload.get("building_id") != building_id:
        await websocket.close(code=4403, reason="Not a building member")
        return

    await ws_manager.connect(websocket, building_id, user_id, role)

    # Send current twin state on connect
    twin = twin_registry.get(building_id)
    if twin:
        try:
            await websocket.send_text(json.dumps({
                "type": "BUILDING_STATE",
                "data": twin.to_dict(),
            }))
        except Exception:
            pass

    try:
        while True:
            data = await websocket.receive_text()
            try:
                message = json.loads(data)
                await _handle_client_message(websocket, building_id, user_id, role, message)
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, building_id)


async def _handle_client_message(
    websocket: WebSocket,
    building_id: str,
    user_id: str,
    role: str,
    message: dict,
) -> None:
    """Handle messages sent from clients to the server via WebSocket."""
    msg_type = message.get("type")

    if msg_type == "PING":
        await websocket.send_text(json.dumps({"type": "PONG"}))

    elif msg_type == "GET_STATE":
        twin = twin_registry.get(building_id)
        if twin:
            await websocket.send_text(json.dumps({
                "type": "BUILDING_STATE",
                "data": twin.to_dict(),
            }))

    elif msg_type == "LOCATION_UPDATE":
        node_id = message.get("node_id")
        twin = twin_registry.get(building_id)
        if isinstance(node_id, str) and twin and node_id in twin.nodes:
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(User).where(User.id == uuid.UUID(user_id), User.is_active.is_(True)))
                user = result.scalar_one_or_none()
                if not user or (user.role not in ("ADMIN", "SECURITY") and user.building_id != building_id):
                    return
                user.current_node = node_id
                user.last_seen = datetime.now(timezone.utc)
                await db.commit()
            await ws_manager.broadcast_to_admins({
                "type": "USER_LOCATION_UPDATED",
                "user_id": user_id,
                "building_id": building_id,
                "node_id": node_id,
            })
