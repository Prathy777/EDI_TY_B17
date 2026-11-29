"""Deterministic, backend-authoritative evacuation allocation.

For each occupied origin, safe paths to each assembly point are generated with
the existing Dijkstra engine. A centralized marginal-cost greedy allocator
assigns occupants one at a time; it includes the flow time implied by the
bottleneck throughput, current route load, and edge hazards. This is a
practical small-building batch allocator, not a claim of globally optimal
multi-commodity flow. Unsafe paths are excluded before balancing.
"""
from __future__ import annotations

import math
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.building import Building
from app.models.incident import EvacuationAssignment, EvacuationAllocation, Incident, RoomOccupancy
from app.models.user import User
from app.services.digital_twin import BuildingDigitalTwin, NodeType
from app.services.routing_engine import routing_engine

EVACUATION_HORIZON_MINUTES = 10


def _candidates(twin: BuildingDigitalTwin, origin: str, accessible: bool = False, horizon: int = EVACUATION_HORIZON_MINUTES) -> list[dict]:
    candidates = []
    for assembly in sorted((n for n in twin.get_exits() if n.type == NodeType.ASSEMBLY_POINT), key=lambda n: n.node_id):
        route = routing_engine.calculate_route(twin, origin, accessible, target_node_id=assembly.node_id)
        if not route.is_valid:
            continue
        exit_nodes = [node_id for node_id in route.path_nodes if twin.nodes[node_id].type == NodeType.EXIT]
        if not exit_nodes or assembly.state.blocked:
            continue
        edges = []
        bottleneck = math.inf
        for left, right in zip(route.path_nodes, route.path_nodes[1:]):
            edge = next((e for e in twin.edges.values() if
                (e.from_node == left and e.to_node == right) or
                (e.bidirectional and e.from_node == right and e.to_node == left)), None)
            if edge is None or edge.state.blocked or not edge.state.passable or edge.state.hazard_level >= 0.9:
                bottleneck = 0
                break
            edges.append(edge.edge_id)
            bottleneck = min(bottleneck, max(0.0, edge.throughput_per_minute))
        if not edges or bottleneck <= 0:
            continue
        exit_node = twin.nodes[exit_nodes[-1]]
        bottleneck = min(bottleneck, max(0.0, exit_node.throughput_per_minute), max(0.0, assembly.throughput_per_minute))
        flow_nodes = [twin.nodes[node_id] for node_id in route.path_nodes[1:]]
        bottleneck = min(bottleneck, *(max(0.0, node.throughput_per_minute) for node in flow_nodes))
        capacity = int(min(
            bottleneck * horizon,
            min(twin.edges[eid].capacity for eid in edges),
            min(node.capacity for node in flow_nodes),
            exit_node.capacity,
            assembly.capacity,
        ))
        if capacity <= 0:
            continue
        candidates.append({
            "exit_node": exit_node.node_id,
            "assembly_node": assembly.node_id,
            "path_nodes": route.path_nodes,
            "instructions": route.instructions,
            "edge_ids": edges,
            "node_ids": [node.node_id for node in flow_nodes],
            "distance_m": route.total_distance_m,
            "travel_time_s": route.total_time_s,
            "safety_score": route.safety_score,
            "throughput_per_minute": bottleneck,
            "capacity": capacity,
        })
    return candidates


async def allocate_evacuation(
    db: AsyncSession,
    incident: Incident,
    twin: BuildingDigitalTwin,
    *,
    planning_horizon_minutes: int = EVACUATION_HORIZON_MINUTES,
) -> dict:
    """Allocate all registered occupants and estimated room occupants.

    The building row lock serializes concurrent allocation requests on
    PostgreSQL. Persisted assignment versions let reconnecting devices fetch
    their current assignment.
    """
    if not 1 <= planning_horizon_minutes <= 120:
        raise ValueError("planning_horizon_minutes must be between 1 and 120")
    building_result = await db.execute(
        select(Building).where(Building.id == incident.building_id).with_for_update()
    )
    if not building_result.scalar_one_or_none():
        raise ValueError("Building not found")

    room_result = await db.execute(select(RoomOccupancy).where(RoomOccupancy.building_id == incident.building_id).order_by(RoomOccupancy.node_id))
    rooms = room_result.scalars().all()
    existing_version_result = await db.execute(
        select(func.max(EvacuationAssignment.assignment_version)).where(EvacuationAssignment.incident_id == incident.id)
    )
    previous_version = existing_version_result.scalar() or 0
    version = previous_version + 1
    previous_rows_result = await db.execute(select(EvacuationAssignment).where(
        EvacuationAssignment.incident_id == incident.id,
        EvacuationAssignment.assignment_version == previous_version,
    )) if previous_version else None
    previous_rows = previous_rows_result.scalars().all() if previous_rows_result else []
    previous_by_user = {str(row.user_id): row for row in previous_rows if row.user_id}
    safe_user_ids = {str(row.user_id) for row in previous_rows if row.user_id and row.status == "SAFE"}
    safe_counts_by_origin: dict[str, int] = defaultdict(int)
    for row in previous_rows:
        if row.user_id and row.status == "SAFE":
            safe_counts_by_origin[row.start_node] += 1
    previous_simulated: dict[tuple[str, str], int] = defaultdict(int)
    for row in previous_rows:
        if row.user_id is None:
            previous_simulated[(row.start_node, row.exit_node)] += row.simulated_count
    users_result = await db.execute(
        select(User).where(User.building_id == incident.building_id, User.is_active.is_(True), User.role == "USER").order_by(User.id)
    )
    users = [user for user in users_result.scalars().all() if str(user.id) not in safe_user_ids]
    room_by_node = {room.node_id: room for room in rooms}
    occupants_by_room: dict[str, list[User]] = defaultdict(list)
    moved_from_origin: dict[str, int] = defaultdict(int)
    current_nodes = {str(user.id): user.current_node for user in users}
    for prior in previous_rows:
        if prior.user_id and prior.status != "SAFE" and current_nodes.get(str(prior.user_id)) and current_nodes[str(prior.user_id)] != prior.start_node:
            moved_from_origin[prior.start_node] += 1
    for user in users:
        if user.current_node in room_by_node:
            occupants_by_room[user.current_node].append(user)

    # Also use a room's occupancy when nobody has registered a phone there.
    demands = []
    for room in rooms:
        if room.node_id not in twin.nodes:
            continue
        room_users = occupants_by_room.get(room.node_id, [])
        previously_safe = safe_counts_by_origin.get(room.node_id, 0)
        moved = moved_from_origin.get(room.node_id, 0)
        total = max(room.current_occupancy, len(room_users) + previously_safe + moved) - previously_safe - moved
        demands.append((room.node_id, room_users, max(0, total - len(room_users))))
    # Users with no configured room occupancy still receive a route; never
    # silently drop a registered person from the plan.
    for user in users:
        if user.current_node and user.current_node in twin.nodes and user.current_node not in room_by_node:
            demands.append((user.current_node, [user], 0))

    if not demands:
        if incident.origin_node and incident.origin_node in twin.nodes:
            demands.append((incident.origin_node, [], 0))
        else:
            raise ValueError("No occupied rooms or located occupants are available for allocation")

    route_counts: dict[str, int] = defaultdict(int)
    edge_counts: dict[str, int] = defaultdict(int)
    node_counts: dict[str, int] = defaultdict(int)
    route_catalog: dict[str, dict] = {}
    user_assignments: list[tuple[User, str, dict]] = []
    user_exits_used: set[str] = set()
    simulated_counts: dict[tuple[str, str], int] = defaultdict(int)
    unassigned_by_origin: dict[str, int] = defaultdict(int)
    assigned_total = 0

    def place(origin: str, candidates: list[dict], preferred_exit: str | None = None, avoid_exits: set[str] | None = None) -> dict | None:
        feasible = []
        for candidate in candidates:
            key = candidate["exit_node"]
            if route_counts[key] >= candidate["capacity"]:
                continue
            if any(edge_counts[eid] >= min(twin.edges[eid].capacity, int(twin.edges[eid].throughput_per_minute * planning_horizon_minutes)) for eid in candidate["edge_ids"]):
                continue
            if any(node_counts[node_id] >= min(twin.nodes[node_id].capacity, int(twin.nodes[node_id].throughput_per_minute * planning_horizon_minutes)) for node_id in candidate["node_ids"]):
                continue
            # Projected clearance time captures bottleneck flow; a convex load
            # penalty spreads people while retaining faster routes when safe.
            projected = (route_counts[key] + 1) / max(candidate["throughput_per_minute"], 0.1) * 60
            score = candidate["travel_time_s"] + projected + 12 * (route_counts[key] / max(candidate["capacity"], 1)) ** 2
            feasible.append((score, key, candidate))
        if not feasible:
            return None
        if avoid_exits:
            diverse = [item for item in feasible if item[1] not in avoid_exits]
            if diverse:
                feasible = diverse
        if preferred_exit:
            stable = [item for item in feasible if item[1] == preferred_exit]
            if stable:
                feasible = stable
        _, key, chosen = min(feasible, key=lambda item: (item[0], item[1]))
        route_counts[key] += 1
        for eid in chosen["edge_ids"]:
            edge_counts[eid] += 1
        for node_id in chosen["node_ids"]:
            node_counts[node_id] += 1
        route_catalog[key] = chosen
        return chosen

    for origin, room_users, simulated_demand in demands:
        candidates = _candidates(twin, origin, horizon=planning_horizon_minutes)
        if not candidates:
            unassigned_by_origin[origin] += len(room_users) + simulated_demand
            continue
        for user in room_users:
            prior = previous_by_user.get(str(user.id))
            candidate = place(origin, candidates, prior.exit_node if prior and prior.start_node == origin else None, user_exits_used)
            if candidate is None:
                unassigned_by_origin[origin] += 1
            else:
                user_exits_used.add(candidate["exit_node"])
                assigned_total += 1
                user_assignments.append((user, origin, candidate))
        preferred_counts = {exit_id: min(count, simulated_demand) for (previous_origin, exit_id), count in previous_simulated.items() if previous_origin == origin}
        for exit_id, preferred_count in sorted(preferred_counts.items()):
            for _ in range(preferred_count):
                candidate = place(origin, candidates, exit_id)
                if candidate is None:
                    unassigned_by_origin[origin] += 1
                else:
                    assigned_total += 1
                    simulated_counts[(origin, candidate["exit_node"])] += 1
        remaining_simulated = simulated_demand - sum(preferred_counts.values())
        for _ in range(max(0, remaining_simulated)):
            candidate = place(origin, candidates)
            if candidate is None:
                unassigned_by_origin[origin] += 1
            else:
                assigned_total += 1
                simulated_counts[(origin, candidate["exit_node"])] += 1

    now = datetime.now(timezone.utc)
    # New versions become authoritative. Previous rows remain as an audit trail.
    for user, origin, candidate in user_assignments:
        db.add(EvacuationAssignment(
            incident_id=incident.id, building_id=incident.building_id,
            user_id=user.id, participant_key=f"user:{user.id}", simulated_count=0,
            start_node=origin, route_nodes=candidate["path_nodes"], route_instructions=candidate["instructions"],
            exit_node=candidate["exit_node"], assembly_node=candidate["assembly_node"],
            assignment_version=version, status="ASSIGNED", assigned_at=now,
        ))
    for (origin, exit_id), count in simulated_counts.items():
        candidate = route_catalog[exit_id]
        db.add(EvacuationAssignment(
            incident_id=incident.id, building_id=incident.building_id,
            participant_key=f"simulated:{origin}:{exit_id}", simulated_count=count,
            start_node=origin, route_nodes=candidate["path_nodes"], route_instructions=candidate["instructions"],
            exit_node=exit_id, assembly_node=candidate["assembly_node"],
            assignment_version=version, status="ASSIGNED", assigned_at=now,
        ))
    await db.flush()

    for user, origin, candidate in user_assignments:
        previous = previous_by_user.get(str(user.id))
        changed = bool(previous and previous.route_nodes != candidate["path_nodes"])
        await _send_user_assignment(incident, user, origin, candidate, version, changed)

    allocation_routes = []
    for exit_id, count in sorted(route_counts.items()):
        candidate = route_catalog[exit_id]
        allocation_routes.append({
            "exit_node": exit_id,
            "exit_label": twin.nodes[exit_id].label,
            "assembly_node": candidate["assembly_node"],
            "assembly_label": twin.nodes[candidate["assembly_node"]].label,
            "occupants": count,
            "capacity_occupants": candidate["capacity"],
            "throughput_per_minute": candidate["throughput_per_minute"],
            "path_nodes": candidate["path_nodes"],
            "distance_m": candidate["distance_m"],
            "travel_time_s": candidate["travel_time_s"],
            "safety_score": candidate["safety_score"],
        })
    total_demand = assigned_total + sum(unassigned_by_origin.values())
    result = {
        "incident_id": str(incident.id), "building_id": incident.building_id,
        "assignment_version": version, "planning_horizon_minutes": planning_horizon_minutes,
        "occupants_requested": total_demand, "occupants_assigned": assigned_total,
        "registered_users_assigned": len(user_assignments),
        "simulated_occupants_assigned": sum(simulated_counts.values()),
        "unassigned_by_origin": dict(unassigned_by_origin),
        "feasible": not any(unassigned_by_origin.values()),
        "routes": allocation_routes,
        "assignments": [
            {"user_id": str(user.id), "name": user.name, "start_node": origin,
             "route_nodes": candidate["path_nodes"], "exit_node": candidate["exit_node"],
             "assembly_node": candidate["assembly_node"], "instructions": candidate["instructions"],
             "assignment_version": version,
             "route_changed": bool(previous_by_user.get(str(user.id)) and previous_by_user[str(user.id)].route_nodes != candidate["path_nodes"])}
            for user, origin, candidate in user_assignments
        ],
    }
    db.add(EvacuationAllocation(
        incident_id=incident.id, building_id=incident.building_id,
        assignment_version=version, planning_horizon_minutes=planning_horizon_minutes,
        occupants_requested=total_demand, occupants_assigned=assigned_total,
        registered_users_assigned=len(user_assignments),
        simulated_occupants_assigned=sum(simulated_counts.values()),
        unassigned_by_origin=dict(unassigned_by_origin),
        feasible=not any(unassigned_by_origin.values()),
    ))
    await db.commit()
    from app.services.websocket_manager import ws_manager
    await ws_manager.broadcast_to_admins({"type": "EVACUATION_ALLOCATION", "building_id": incident.building_id, "data": result})
    await ws_manager.broadcast_to_building(incident.building_id, {
        "type": "EVACUATION_ALLOCATION_UPDATED",
        "incident_id": str(incident.id), "assignment_version": version,
        "occupants_assigned": assigned_total,
        "feasible": not any(unassigned_by_origin.values()),
        "route_totals": [{"exit_node": route["exit_node"], "occupants": route["occupants"]} for route in allocation_routes],
    })
    return result


async def _send_user_assignment(incident: Incident, user: User, origin: str, candidate: dict, version: int, changed: bool) -> None:
    from app.services.websocket_manager import ws_manager
    await ws_manager.send_to_user(incident.building_id, str(user.id), {
        "type": "ROUTE_UPDATED" if changed else "ROUTE_ASSIGNED", "incident_id": str(incident.id),
        "emergency_type": incident.type, "origin_node": incident.origin_node,
        "current_node": origin, "route_nodes": candidate["path_nodes"],
        "exit_node": candidate["exit_node"], "assembly_node": candidate["assembly_node"],
        "instructions": candidate["instructions"],
        "route_status": "ASSIGNED", "assignment_version": version,
    })
