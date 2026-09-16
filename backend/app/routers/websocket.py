"""WebSocket router — real-time connection endpoint"""
import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, HTTPException
from app.services.websocket_manager import ws_manager
from app.services.digital_twin import twin_registry
from app.config import settings
from jose import JWTError, jwt

router = APIRouter(tags=["websocket"])


async def _authenticate_ws(token: str) -> dict:
    """Validate JWT token for WebSocket connections."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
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
    user_id = payload.get("sub", "anonymous")
    role = payload.get("role", "USER")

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
        # Client updates their current node
        node_id = message.get("node_id")
        if node_id:
            await ws_manager.broadcast_to_admins({
                "type": "USER_LOCATION_UPDATED",
                "user_id": user_id,
                "building_id": building_id,
                "node_id": node_id,
            })
