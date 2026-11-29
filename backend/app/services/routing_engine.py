"""
Routing Engine
==============
Dijkstra-based safe evacuation routing over the building graph.
Safety cost >> distance cost — ensures safest path, not shortest.
"""
from __future__ import annotations
import heapq
from dataclasses import dataclass, field
from typing import Optional
from app.services.digital_twin import BuildingDigitalTwin, Node, Edge, NodeType, EdgeType
from app.config import settings


@dataclass
class RouteStep:
    node_id: str
    label: str
    floor: int
    instruction: str
    edge_type: Optional[str] = None
    distance_m: float = 0.0
    time_s: float = 0.0


@dataclass(order=False)
class RouteResult:
    path_nodes: list[str]
    steps: list[RouteStep]
    instructions: list[str]
    total_distance_m: float
    total_time_s: float
    total_cost: float
    safety_score: float           # 1.0 = completely safe, 0.0 = maximally hazardous
    target_node_id: str
    target_label: str
    is_valid: bool = True
    error: Optional[str] = None


def _edge_cost(
    edge: Edge,
    target_node: Node,
    dist_w: float,
    hazard_w: float,
    congestion_w: float,
    floor_change_cost: float,
) -> float:
    """Compute composite safety cost for traversing an edge."""
    if edge.state.blocked or not edge.state.passable:
        return float("inf")

    # Normalise distance to 0-1 scale (assume max corridor is 100m)
    dist_norm = edge.distance_m / 100.0

    # Edge-level hazard
    hazard = max(edge.state.hazard_level, target_node.state.hazard_level)

    # Congestion
    congestion = edge.state.congestion

    # Floor change penalty
    floor_penalty = floor_change_cost if edge.floor_change else 0.0

    # Blocked target node = infinite cost
    if target_node.state.blocked:
        return float("inf")

    # Extreme hazard — effectively impassable
    if hazard >= 0.9:
        return float("inf")

    cost = (
        dist_w * dist_norm
        + hazard_w * hazard
        + congestion_w * congestion
        + floor_penalty
    )
    return cost


class RoutingEngine:
    """
    Computes safest evacuation routes using Dijkstra over the Digital Twin graph.
    """

    def __init__(self):
        self.distance_weight = settings.ROUTING_DISTANCE_WEIGHT
        self.hazard_weight = settings.ROUTING_HAZARD_WEIGHT
        self.congestion_weight = settings.ROUTING_CONGESTION_WEIGHT
        self.floor_change_cost = settings.ROUTING_FLOOR_CHANGE_COST

    def calculate_route(
        self,
        twin: BuildingDigitalTwin,
        start_node_id: str,
        accessibility_required: bool = False,
        target_node_id: Optional[str] = None,
    ) -> RouteResult:
        """
        Find the safest evacuation route from start_node to any available exit/assembly point.
        Returns the best (lowest cost) route.
        """
        if start_node_id not in twin.nodes:
            return RouteResult(
                path_nodes=[], steps=[], instructions=[],
                total_distance_m=0, total_time_s=0, total_cost=float("inf"),
                safety_score=0.0, target_node_id="", target_label="",
                is_valid=False, error=f"Start node '{start_node_id}' not found",
            )

        # Find all valid target nodes
        targets = {
            n.node_id for n in twin.get_exits()
            if (not accessibility_required or n.accessible)
            and (target_node_id is None or n.node_id == target_node_id)
        }
        if not targets:
            return RouteResult(
                path_nodes=[], steps=[], instructions=[],
                total_distance_m=0, total_time_s=0, total_cost=float("inf"),
                safety_score=0.0, target_node_id="", target_label="",
                is_valid=False, error="No safe exits available",
            )

        # Build adjacency from edges
        adjacency: dict[str, list[tuple[str, Edge]]] = {nid: [] for nid in twin.nodes}
        for edge in twin.edges.values():
            if not edge.state.blocked and edge.state.passable:
                if accessibility_required and not edge.accessible:
                    continue
                adjacency[edge.from_node].append((edge.to_node, edge))
                if edge.bidirectional:
                    adjacency[edge.to_node].append((edge.from_node, edge))

        # Dijkstra
        dist: dict[str, float] = {nid: float("inf") for nid in twin.nodes}
        dist[start_node_id] = 0.0
        prev: dict[str, Optional[str]] = {nid: None for nid in twin.nodes}
        prev_edge: dict[str, Optional[Edge]] = {nid: None for nid in twin.nodes}
        pq: list[tuple[float, str]] = [(0.0, start_node_id)]

        while pq:
            cost, u = heapq.heappop(pq)
            if cost > dist[u]:
                continue
            if u in targets:
                # Found best exit
                return self._build_result(twin, prev, prev_edge, start_node_id, u, dist[u])
            for v, edge in adjacency.get(u, []):
                target_node = twin.nodes[v]
                c = _edge_cost(
                    edge, target_node,
                    self.distance_weight, self.hazard_weight,
                    self.congestion_weight, self.floor_change_cost,
                )
                new_cost = dist[u] + c
                if new_cost < dist[v]:
                    dist[v] = new_cost
                    prev[v] = u
                    prev_edge[v] = edge
                    heapq.heappush(pq, (new_cost, v))

        return RouteResult(
            path_nodes=[], steps=[], instructions=[],
            total_distance_m=0, total_time_s=0, total_cost=float("inf"),
            safety_score=0.0, target_node_id="", target_label="",
            is_valid=False, error="No path to any safe exit",
        )

    def _build_result(
        self,
        twin: BuildingDigitalTwin,
        prev: dict,
        prev_edge: dict,
        start: str,
        target: str,
        total_cost: float,
    ) -> RouteResult:
        # Reconstruct path
        path = []
        cur = target
        while cur is not None:
            path.append(cur)
            cur = prev[cur]
        path.reverse()

        # Build steps
        steps: list[RouteStep] = []
        total_dist = 0.0
        total_time = 0.0
        total_hazard = 0.0

        for i, node_id in enumerate(path):
            node = twin.nodes[node_id]
            edge = prev_edge.get(node_id) if i > 0 else None
            dist = edge.distance_m if edge else 0.0
            time = edge.traversal_time_s if edge else 0.0
            total_dist += dist
            total_time += time
            total_hazard += node.state.hazard_level

            instruction = self._generate_instruction(
                twin, path, i, node, edge
            )
            steps.append(RouteStep(
                node_id=node_id,
                label=node.label,
                floor=node.floor,
                instruction=instruction,
                edge_type=edge.type.value if edge else None,
                distance_m=dist,
                time_s=time,
            ))

        safety_score = 1.0 - (total_hazard / max(len(path), 1))
        safety_score = max(0.0, min(1.0, safety_score))

        target_node = twin.nodes[target]
        return RouteResult(
            path_nodes=path,
            steps=steps,
            instructions=[s.instruction for s in steps if s.instruction],
            total_distance_m=total_dist,
            total_time_s=total_time,
            total_cost=total_cost,
            safety_score=safety_score,
            target_node_id=target,
            target_label=target_node.label,
            is_valid=True,
        )

    def _generate_instruction(
        self,
        twin: BuildingDigitalTwin,
        path: list[str],
        index: int,
        node: Node,
        edge: Optional[Edge],
    ) -> str:
        """Generate a human-readable step instruction."""
        if index == 0:
            return f"Start evacuation from {node.label}."

        prev_node = twin.nodes[path[index - 1]]

        if edge and edge.type == EdgeType.STAIRCASE:
            direction = "down" if (edge.floor_from or 0) > (edge.floor_to or 0) else "up"
            return f"Take the staircase {direction} to Floor {node.floor} — {node.label}."

        if node.type == NodeType.EXIT:
            return f"EXIT through {node.label}. Leave the building now."

        if node.type == NodeType.ASSEMBLY_POINT:
            return f"Proceed to {node.label}. This is your assembly point. You are safe."

        if node.type == NodeType.JUNCTION:
            return f"Continue to the junction at {node.label}."

        if node.type in (NodeType.CORRIDOR, NodeType.ROOM):
            return f"Move through {node.label}."

        return f"Proceed to {node.label}."

    def check_route_affected(
        self,
        path_nodes: list[str],
        changed_node_id: Optional[str] = None,
        changed_edge_id: Optional[str] = None,
        twin: Optional[BuildingDigitalTwin] = None,
    ) -> bool:
        """Check whether a change affects an existing route."""
        if changed_node_id and changed_node_id in path_nodes:
            if twin:
                node = twin.nodes.get(changed_node_id)
                if node and (node.state.blocked or node.state.hazard_level > 0.7):
                    return True
            else:
                return True

        if changed_edge_id and twin:
            edge = twin.edges.get(changed_edge_id)
            if edge and (edge.state.blocked or not edge.state.passable):
                # Check if edge connects any two consecutive nodes in path
                for i in range(len(path_nodes) - 1):
                    if (
                        (edge.from_node == path_nodes[i] and edge.to_node == path_nodes[i + 1])
                        or (edge.bidirectional and edge.to_node == path_nodes[i] and edge.from_node == path_nodes[i + 1])
                    ):
                        return True
        return False


# Global routing engine instance
routing_engine = RoutingEngine()
