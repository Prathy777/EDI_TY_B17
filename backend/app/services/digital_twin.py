"""
Digital Twin Manager
====================
Central in-memory state of the building graph.
Mirrors the physical building's current condition.
All services read and write through this manager.
"""
from __future__ import annotations
import asyncio
import copy
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


class NodeStatus(str, Enum):
    SAFE = "SAFE"
    CAUTION = "CAUTION"
    DANGER = "DANGER"
    BLOCKED = "BLOCKED"
    EVACUATING = "EVACUATING"
    CLEARED = "CLEARED"


class NodeType(str, Enum):
    ROOM = "ROOM"
    CORRIDOR = "CORRIDOR"
    JUNCTION = "JUNCTION"
    STAIRCASE = "STAIRCASE"
    LIFT = "LIFT"
    EXIT = "EXIT"
    ASSEMBLY_POINT = "ASSEMBLY_POINT"
    DOOR = "DOOR"


class EdgeType(str, Enum):
    CORRIDOR = "CORRIDOR"
    DOOR = "DOOR"
    STAIRCASE = "STAIRCASE"
    RAMP = "RAMP"
    WALKWAY = "WALKWAY"


class BuildingStatus(str, Enum):
    SAFE = "SAFE"
    CAUTION = "CAUTION"
    EMERGENCY = "EMERGENCY"


@dataclass
class NodeState:
    status: NodeStatus = NodeStatus.SAFE
    hazard_type: Optional[str] = None
    hazard_level: float = 0.0       # 0.0 (safe) to 1.0 (deadly)
    blocked: bool = False
    current_occupancy: int = 0
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class EdgeState:
    passable: bool = True
    hazard_level: float = 0.0
    congestion: float = 0.0         # 0.0 (empty) to 1.0 (full)
    blocked: bool = False
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Node:
    node_id: str
    label: str
    type: NodeType
    floor: int
    position: dict[str, float]      # {x, y} for map rendering
    capacity: int = 50
    throughput_per_minute: float = 12.0
    current_occupancy: int = 0
    sensors: list[str] = field(default_factory=list)
    accessible: bool = True         # wheelchair accessible
    state: NodeState = field(default_factory=NodeState)

    def to_dict(self) -> dict:
        return {
            "node_id": self.node_id,
            "label": self.label,
            "type": self.type.value,
            "floor": self.floor,
            "position": self.position,
            "capacity": self.capacity,
            "throughput_per_minute": self.throughput_per_minute,
            "current_occupancy": self.current_occupancy,
            "sensors": self.sensors,
            "accessible": self.accessible,
            "state": {
                "status": self.state.status.value,
                "hazard_type": self.state.hazard_type,
                "hazard_level": self.state.hazard_level,
                "blocked": self.state.blocked,
                "last_updated": self.state.last_updated.isoformat(),
            },
        }


@dataclass
class Edge:
    edge_id: str
    from_node: str
    to_node: str
    type: EdgeType
    distance_m: float
    traversal_time_s: float
    bidirectional: bool = True
    capacity: int = 100
    throughput_per_minute: float = 12.0
    occupancy_estimate: int = 0
    accessible: bool = True
    floor_change: bool = False
    floor_from: Optional[int] = None
    floor_to: Optional[int] = None
    state: EdgeState = field(default_factory=EdgeState)

    def to_dict(self) -> dict:
        return {
            "edge_id": self.edge_id,
            "from_node": self.from_node,
            "to_node": self.to_node,
            "type": self.type.value,
            "distance_m": self.distance_m,
            "traversal_time_s": self.traversal_time_s,
            "capacity": self.capacity,
            "throughput_per_minute": self.throughput_per_minute,
            "occupancy_estimate": self.occupancy_estimate,
            "bidirectional": self.bidirectional,
            "accessible": self.accessible,
            "floor_change": self.floor_change,
            "floor_from": self.floor_from,
            "floor_to": self.floor_to,
            "state": {
                "passable": self.state.passable,
                "hazard_level": self.state.hazard_level,
                "congestion": self.state.congestion,
                "blocked": self.state.blocked,
                "last_updated": self.state.last_updated.isoformat(),
            },
        }


class BuildingDigitalTwin:
    """
    Live digital twin for one building.
    Maintains nodes and edges with their current states.
    """

    def __init__(self, building_id: str, name: str):
        self.building_id = building_id
        self.name = name
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}
        self.overall_status: BuildingStatus = BuildingStatus.SAFE
        self.active_incidents: list[str] = []
        self._incident_nodes: dict[str, set[str]] = {}
        self._incident_origins: dict[str, str] = {}
        self._incident_edges: dict[str, set[str]] = {}
        self._incident_blocked_nodes: dict[str, set[str]] = {}
        self._incident_blocked_edges: dict[str, set[str]] = {}
        self.last_updated: datetime = datetime.now(timezone.utc)
        self._change_callbacks: list = []  # coroutines called on any state change

    # -------------------------------------------------------------------------
    # Graph Construction
    # -------------------------------------------------------------------------

    def add_node(self, node: Node) -> None:
        self.nodes[node.node_id] = node

    def add_edge(self, edge: Edge) -> None:
        self.edges[edge.edge_id] = edge

    def load_from_dict(self, graph_dict: dict) -> None:
        """Load graph from JSON-serialisable dict (e.g., from database)."""
        for n in graph_dict.get("nodes", []):
            node = Node(
                node_id=n["node_id"],
                label=n["label"],
                type=NodeType(n["type"]),
                floor=n["floor"],
                position=n.get("position", {"x": 0, "y": 0}),
                capacity=n.get("capacity", 50),
                throughput_per_minute=n.get("throughput_per_minute", 12.0),
                sensors=n.get("sensors", []),
                accessible=n.get("accessible", True),
            )
            if "state" in n:
                node.state.status = NodeStatus(n["state"].get("status", "SAFE"))
                node.state.hazard_level = n["state"].get("hazard_level", 0.0)
                node.state.blocked = n["state"].get("blocked", False)
            self.nodes[node.node_id] = node

        for e in graph_dict.get("edges", []):
            edge = Edge(
                edge_id=e["edge_id"],
                from_node=e["from_node"],
                to_node=e["to_node"],
                type=EdgeType(e["type"]),
                distance_m=e["distance_m"],
                traversal_time_s=e["traversal_time_s"],
                capacity=e.get("capacity", 100),
                throughput_per_minute=e.get("throughput_per_minute", 12.0),
                occupancy_estimate=e.get("occupancy_estimate", 0),
                bidirectional=e.get("bidirectional", True),
                accessible=e.get("accessible", True),
                floor_change=e.get("floor_change", False),
                floor_from=e.get("floor_from"),
                floor_to=e.get("floor_to"),
            )
            self.edges[edge.edge_id] = edge

    def to_dict(self) -> dict:
        return {
            "building_id": self.building_id,
            "name": self.name,
            "overall_status": self.overall_status.value,
            "active_incidents": self.active_incidents,
            "last_updated": self.last_updated.isoformat(),
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges.values()],
        }

    # -------------------------------------------------------------------------
    # State Updates
    # -------------------------------------------------------------------------

    async def update_node_state(
        self,
        node_id: str,
        status: Optional[NodeStatus] = None,
        hazard_type: Optional[str] = None,
        hazard_level: Optional[float] = None,
        blocked: Optional[bool] = None,
    ) -> dict:
        """Update a node's state and notify all listeners."""
        node = self.nodes.get(node_id)
        if not node:
            return {}

        if status is not None:
            node.state.status = status
        if hazard_type is not None:
            node.state.hazard_type = hazard_type
        if hazard_level is not None:
            node.state.hazard_level = hazard_level
        if blocked is not None:
            node.state.blocked = blocked
            if blocked:
                node.state.status = NodeStatus.BLOCKED

        node.state.last_updated = datetime.now(timezone.utc)
        self.last_updated = datetime.now(timezone.utc)

        change = {"type": "NODE_UPDATED", "node": node.to_dict()}
        await self._notify_change(change)
        self._recalculate_overall_status()
        return change

    async def update_edge_state(
        self,
        edge_id: str,
        passable: Optional[bool] = None,
        hazard_level: Optional[float] = None,
        congestion: Optional[float] = None,
        blocked: Optional[bool] = None,
    ) -> dict:
        """Update an edge's state and notify all listeners."""
        edge = self.edges.get(edge_id)
        if not edge:
            return {}

        if passable is not None:
            edge.state.passable = passable
        if hazard_level is not None:
            edge.state.hazard_level = hazard_level
        if congestion is not None:
            edge.state.congestion = congestion
        if blocked is not None:
            edge.state.blocked = blocked
            if blocked:
                edge.state.passable = False

        edge.state.last_updated = datetime.now(timezone.utc)
        self.last_updated = datetime.now(timezone.utc)

        change = {"type": "EDGE_UPDATED", "edge": edge.to_dict()}
        await self._notify_change(change)
        return change

    async def apply_incident(self, incident_id: str, origin_node_id: str, hazard_type: str) -> list[dict]:
        """Mark incident origin node as DANGER and adjacent edges as hazardous."""
        changes = []
        if incident_id not in self.active_incidents:
            self.active_incidents.append(incident_id)

        affected_nodes = {origin_node_id}
        affected_edges = set()
        for edge in self.edges.values():
            if edge.from_node == origin_node_id or (edge.bidirectional and edge.to_node == origin_node_id):
                affected_edges.add(edge.edge_id)
                affected_nodes.add(edge.to_node if edge.from_node == origin_node_id else edge.from_node)
        self._incident_nodes[incident_id] = affected_nodes
        self._incident_origins[incident_id] = origin_node_id
        self._incident_edges[incident_id] = affected_edges

        change = await self.update_node_state(
            origin_node_id,
            status=NodeStatus.DANGER,
            hazard_type=hazard_type,
            hazard_level=0.95,
        )
        changes.append(change)

        # Apply caution to adjacent nodes via connecting edges
        for edge in self.edges.values():
            adjacent_node_id = None
            if edge.from_node == origin_node_id:
                adjacent_node_id = edge.to_node
            elif edge.to_node == origin_node_id and edge.bidirectional:
                adjacent_node_id = edge.from_node

            if adjacent_node_id:
                adj_node = self.nodes.get(adjacent_node_id)
                if adj_node and adj_node.state.status == NodeStatus.SAFE:
                    change = await self.update_node_state(
                        adjacent_node_id,
                        status=NodeStatus.CAUTION,
                        hazard_level=0.3,
                    )
                    changes.append(change)
                # Adjacent edges also become slightly hazardous
                await self.update_edge_state(edge.edge_id, hazard_level=0.2)

        self._recalculate_overall_status()
        return changes

    async def resolve_incident(self, incident_id: str, origin_node_id: str) -> None:
        """Remove this incident's hazard and closure effects from the twin."""
        if incident_id in self.active_incidents:
            self.active_incidents.remove(incident_id)
        affected_nodes = self._incident_nodes.pop(incident_id, {origin_node_id})
        self._incident_origins.pop(incident_id, None)
        affected_edges = self._incident_edges.pop(incident_id, set())
        blocked_nodes = self._incident_blocked_nodes.pop(incident_id, set())
        blocked_edges = self._incident_blocked_edges.pop(incident_id, set())

        for node_id in affected_nodes | blocked_nodes:
            node = self.nodes.get(node_id)
            if not node:
                continue
            if any(node_id in nodes for nodes in self._incident_blocked_nodes.values()):
                await self.update_node_state(node_id, status=NodeStatus.BLOCKED, blocked=True)
            elif any(node_id in nodes for nodes in self._incident_nodes.values()):
                is_origin = any(node_id == self._incident_origins.get(i) for i in self._incident_nodes)
                await self.update_node_state(
                    node_id,
                    status=NodeStatus.DANGER if is_origin else NodeStatus.CAUTION,
                    hazard_level=0.95 if is_origin else 0.3,
                    hazard_type="ACTIVE_INCIDENT" if is_origin else None,
                    blocked=False,
                )
            else:
                await self.update_node_state(node_id, status=NodeStatus.SAFE, hazard_level=0.0, hazard_type=None, blocked=False)

        for edge_id in affected_edges | blocked_edges:
            edge = self.edges.get(edge_id)
            if not edge:
                continue
            if any(edge_id in edges for edges in self._incident_blocked_edges.values()):
                await self.update_edge_state(edge_id, passable=False, blocked=True)
            else:
                hazard = 0.2 if any(edge_id in edges for edges in self._incident_edges.values()) else 0.0
                await self.update_edge_state(edge_id, passable=True, blocked=False, hazard_level=hazard)
        self._recalculate_overall_status()

    def mark_node_blocked(self, incident_id: str, node_id: str) -> dict:
        self._incident_blocked_nodes.setdefault(incident_id, set()).add(node_id)
        return {"node_id": node_id}

    def mark_edge_blocked(self, incident_id: str, edge_id: str) -> dict:
        self._incident_blocked_edges.setdefault(incident_id, set()).add(edge_id)
        return {"edge_id": edge_id}

    async def apply_delta(self, delta: dict) -> None:
        """Apply a compact state delta (used for local/offline sync)."""
        for change in delta.get("changes", []):
            if "node_id" in change:
                await self.update_node_state(
                    change["node_id"],
                    status=NodeStatus(change["status"]) if "status" in change else None,
                    hazard_level=change.get("hazard_level"),
                    blocked=change.get("blocked"),
                )
            elif "edge_id" in change:
                await self.update_edge_state(
                    change["edge_id"],
                    passable=change.get("passable"),
                    blocked=change.get("blocked"),
                    hazard_level=change.get("hazard_level"),
                )

    # -------------------------------------------------------------------------
    # Queries
    # -------------------------------------------------------------------------

    def get_nodes_by_type(self, types: list[NodeType]) -> list[Node]:
        return [n for n in self.nodes.values() if n.type in types]

    def get_exits(self) -> list[Node]:
        return [
            n for n in self.nodes.values()
            if n.type in (NodeType.EXIT, NodeType.ASSEMBLY_POINT)
            and not n.state.blocked
            and n.state.status != NodeStatus.BLOCKED
        ]

    def get_passable_edges(self, accessibility_required: bool = False) -> list[Edge]:
        return [
            e for e in self.edges.values()
            if e.state.passable and not e.state.blocked
            and (not accessibility_required or e.accessible)
        ]

    def get_node(self, node_id: str) -> Optional[Node]:
        return self.nodes.get(node_id)

    def get_state_delta(self) -> dict:
        """Return minimal delta for offline sync."""
        changes = []
        for node in self.nodes.values():
            if node.state.status != NodeStatus.SAFE or node.state.blocked:
                changes.append({
                    "node_id": node.node_id,
                    "status": node.state.status.value,
                    "hazard_level": node.state.hazard_level,
                    "blocked": node.state.blocked,
                })
        for edge in self.edges.values():
            if not edge.state.passable or edge.state.blocked or edge.state.hazard_level > 0:
                changes.append({
                    "edge_id": edge.edge_id,
                    "passable": edge.state.passable,
                    "blocked": edge.state.blocked,
                    "hazard_level": edge.state.hazard_level,
                })
        return {
            "type": "GRAPH_DELTA",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "building_id": self.building_id,
            "overall_status": self.overall_status.value,
            "changes": changes,
        }

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    def _recalculate_overall_status(self) -> None:
        if any(n.state.status == NodeStatus.DANGER for n in self.nodes.values()):
            self.overall_status = BuildingStatus.EMERGENCY
        elif any(n.state.status == NodeStatus.CAUTION for n in self.nodes.values()):
            self.overall_status = BuildingStatus.CAUTION
        else:
            self.overall_status = BuildingStatus.SAFE

    def register_change_callback(self, callback) -> None:
        self._change_callbacks.append(callback)

    async def _notify_change(self, change: dict) -> None:
        for cb in self._change_callbacks:
            try:
                await cb(self.building_id, change)
            except Exception:
                pass


# -------------------------------------------------------------------------
# Global Twin Registry
# -------------------------------------------------------------------------

class DigitalTwinRegistry:
    """Singleton registry of all building digital twins."""

    def __init__(self):
        self._twins: dict[str, BuildingDigitalTwin] = {}

    def get(self, building_id: str) -> Optional[BuildingDigitalTwin]:
        return self._twins.get(building_id)

    def register(self, twin: BuildingDigitalTwin) -> None:
        self._twins[twin.building_id] = twin

    def all(self) -> list[BuildingDigitalTwin]:
        return list(self._twins.values())

    def load_demo_building(self) -> BuildingDigitalTwin:
        """Load a sample Engineering Block A for development/demo."""
        twin = BuildingDigitalTwin("bldg_001", "Engineering Block A")
        twin.load_from_dict(DEMO_BUILDING_GRAPH)
        self.register(twin)
        return twin


# -------------------------------------------------------------------------
# Demo Building Graph
# -------------------------------------------------------------------------
DEMO_BUILDING_GRAPH = {
    "nodes": [
        # Floor 2
        {"node_id": "n_201", "label": "Room 201", "type": "ROOM", "floor": 2, "position": {"x": 100, "y": 200}, "capacity": 35, "sensors": []},
        {"node_id": "n_202", "label": "Room 202", "type": "ROOM", "floor": 2, "position": {"x": 100, "y": 280}, "capacity": 25, "sensors": []},
        {"node_id": "n_lab204", "label": "Lab 204", "type": "ROOM", "floor": 2, "position": {"x": 340, "y": 280}, "capacity": 40, "sensors": ["sensor_smoke_204", "sensor_temp_204", "sensor_motion_204"]},
        {"node_id": "n_corrA", "label": "Corridor A", "type": "CORRIDOR", "floor": 2, "position": {"x": 220, "y": 200}, "capacity": 80, "sensors": ["sensor_smoke_corrA"]},
        {"node_id": "n_corrB", "label": "Corridor B", "type": "CORRIDOR", "floor": 2, "position": {"x": 220, "y": 280}, "capacity": 80, "sensors": []},
        {"node_id": "n_junc_f2", "label": "Junction F2", "type": "JUNCTION", "floor": 2, "position": {"x": 340, "y": 200}, "capacity": 60, "sensors": []},
        {"node_id": "n_stairA_f2", "label": "Staircase A (F2)", "type": "STAIRCASE", "floor": 2, "position": {"x": 460, "y": 200}, "capacity": 40, "sensors": []},
        {"node_id": "n_stairB_f2", "label": "Staircase B (F2)", "type": "STAIRCASE", "floor": 2, "position": {"x": 460, "y": 280}, "capacity": 40, "sensors": []},
        # Floor 1
        {"node_id": "n_stairA_f1", "label": "Staircase A (F1)", "type": "STAIRCASE", "floor": 1, "position": {"x": 460, "y": 120}, "capacity": 40, "sensors": []},
        {"node_id": "n_stairB_f1", "label": "Staircase B (F1)", "type": "STAIRCASE", "floor": 1, "position": {"x": 460, "y": 360}, "capacity": 40, "sensors": []},
        # Ground Floor
        {"node_id": "n_stairA_gf", "label": "Staircase A (GF)", "type": "STAIRCASE", "floor": 0, "position": {"x": 460, "y": 80}, "capacity": 40, "sensors": []},
        {"node_id": "n_stairB_gf", "label": "Staircase B (GF)", "type": "STAIRCASE", "floor": 0, "position": {"x": 460, "y": 400}, "capacity": 40, "sensors": []},
        {"node_id": "n_exitA", "label": "Exit A (East)", "type": "EXIT", "floor": 0, "position": {"x": 580, "y": 80}, "capacity": 200, "sensors": []},
        {"node_id": "n_exitB", "label": "Exit B (West)", "type": "EXIT", "floor": 0, "position": {"x": 580, "y": 400}, "capacity": 200, "sensors": []},
        {"node_id": "n_assemblyA", "label": "Assembly Ground A", "type": "ASSEMBLY_POINT", "floor": 0, "position": {"x": 700, "y": 80, "map_x": 700, "map_y": 320}, "capacity": 500, "sensors": []},
        {"node_id": "n_assemblyB", "label": "Assembly Ground B", "type": "ASSEMBLY_POINT", "floor": 0, "position": {"x": 700, "y": 400, "map_x": 900, "map_y": 320}, "capacity": 500, "sensors": []},
    ],
    "edges": [
        # Floor 2 connections
        {"edge_id": "e_201_corrA", "from_node": "n_201", "to_node": "n_corrA", "type": "CORRIDOR", "distance_m": 15, "traversal_time_s": 12},
        {"edge_id": "e_202_corrB", "from_node": "n_202", "to_node": "n_corrB", "type": "CORRIDOR", "distance_m": 15, "traversal_time_s": 12},
        {"edge_id": "e_corrA_junc", "from_node": "n_corrA", "to_node": "n_junc_f2", "type": "CORRIDOR", "distance_m": 20, "traversal_time_s": 16},
        {"edge_id": "e_corrB_junc", "from_node": "n_corrB", "to_node": "n_junc_f2", "type": "CORRIDOR", "distance_m": 20, "traversal_time_s": 16},
        {"edge_id": "e_lab204_corrB", "from_node": "n_lab204", "to_node": "n_corrB", "type": "DOOR", "distance_m": 5, "traversal_time_s": 5},
        {"edge_id": "e_junc_stairA_f2", "from_node": "n_junc_f2", "to_node": "n_stairA_f2", "type": "CORRIDOR", "distance_m": 18, "traversal_time_s": 14},
        {"edge_id": "e_junc_stairB_f2", "from_node": "n_junc_f2", "to_node": "n_stairB_f2", "type": "CORRIDOR", "distance_m": 18, "traversal_time_s": 14},
        # Vertical: Floor 2 → Floor 1
        {"edge_id": "e_stairA_f2_f1", "from_node": "n_stairA_f2", "to_node": "n_stairA_f1", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 2, "floor_to": 1},
        {"edge_id": "e_stairB_f2_f1", "from_node": "n_stairB_f2", "to_node": "n_stairB_f1", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 2, "floor_to": 1},
        # Vertical: Floor 1 → Ground
        {"edge_id": "e_stairA_f1_gf", "from_node": "n_stairA_f1", "to_node": "n_stairA_gf", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 1, "floor_to": 0},
        {"edge_id": "e_stairB_f1_gf", "from_node": "n_stairB_f1", "to_node": "n_stairB_gf", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 1, "floor_to": 0},
        # Ground → Exits
        {"edge_id": "e_stairA_gf_exitA", "from_node": "n_stairA_gf", "to_node": "n_exitA", "type": "CORRIDOR", "distance_m": 20, "traversal_time_s": 16},
        {"edge_id": "e_stairB_gf_exitB", "from_node": "n_stairB_gf", "to_node": "n_exitB", "type": "CORRIDOR", "distance_m": 20, "traversal_time_s": 16},
        # Exit → Assembly
        {"edge_id": "e_exitA_assembly", "from_node": "n_exitA", "to_node": "n_assemblyA", "type": "WALKWAY", "distance_m": 50, "traversal_time_s": 40},
        {"edge_id": "e_exitB_assembly", "from_node": "n_exitB", "to_node": "n_assemblyB", "type": "WALKWAY", "distance_m": 50, "traversal_time_s": 40},
    ],
}

# Extra rooms and looped corridors make the demo resilient to one failed link
# and show useful alternative routes on every mapped floor.
DEMO_BUILDING_GRAPH["nodes"].extend([
    # Floor 2: a second cross-corridor and junction provide a bypass around
    # either of the original corridor-to-junction connections.
    {"node_id": "n_203", "label": "Room 203", "type": "ROOM", "floor": 2, "position": {"x": 115, "y": 300, "map_x": 115, "map_y": 300}, "capacity": 40, "sensors": ["sensor_smoke_203"]},
    {"node_id": "n_205", "label": "Room 205", "type": "ROOM", "floor": 2, "position": {"x": 350, "y": 300, "map_x": 350, "map_y": 300}, "capacity": 32, "sensors": []},
    {"node_id": "n_corrC_f2", "label": "Cross Corridor F2", "type": "CORRIDOR", "floor": 2, "position": {"x": 350, "y": 145, "map_x": 350, "map_y": 145}, "capacity": 70, "sensors": []},
    {"node_id": "n_juncC_f2", "label": "Junction C · F2", "type": "JUNCTION", "floor": 2, "position": {"x": 790, "y": 300, "map_x": 790, "map_y": 300}, "capacity": 55, "sensors": []},
    # Floor 1: two occupied rooms and a loop between parallel corridors.
    {"node_id": "n_101", "label": "Room 101", "type": "ROOM", "floor": 1, "position": {"x": 115, "y": 85, "map_x": 115, "map_y": 85}, "capacity": 30, "sensors": ["sensor_smoke_101"]},
    {"node_id": "n_102", "label": "Room 102", "type": "ROOM", "floor": 1, "position": {"x": 115, "y": 220, "map_x": 115, "map_y": 220}, "capacity": 26, "sensors": []},
    {"node_id": "n_corrA_f1", "label": "North Corridor F1", "type": "CORRIDOR", "floor": 1, "position": {"x": 350, "y": 85, "map_x": 350, "map_y": 85}, "capacity": 75, "sensors": []},
    {"node_id": "n_corrB_f1", "label": "South Corridor F1", "type": "CORRIDOR", "floor": 1, "position": {"x": 350, "y": 220, "map_x": 350, "map_y": 220}, "capacity": 75, "sensors": []},
    {"node_id": "n_juncC_f1", "label": "Junction C · F1", "type": "JUNCTION", "floor": 1, "position": {"x": 620, "y": 150, "map_x": 620, "map_y": 150}, "capacity": 55, "sensors": []},
    # Ground floor: two occupied rooms can reach either stair and either exit.
    {"node_id": "n_001", "label": "Reception", "type": "ROOM", "floor": 0, "position": {"x": 100, "y": 85, "map_x": 100, "map_y": 85}, "capacity": 45, "sensors": []},
    {"node_id": "n_002", "label": "Security Office", "type": "ROOM", "floor": 0, "position": {"x": 100, "y": 220, "map_x": 100, "map_y": 220}, "capacity": 18, "sensors": []},
    {"node_id": "n_corrA_gf", "label": "North Corridor GF", "type": "CORRIDOR", "floor": 0, "position": {"x": 320, "y": 85, "map_x": 320, "map_y": 85}, "capacity": 90, "sensors": []},
    {"node_id": "n_corrB_gf", "label": "South Corridor GF", "type": "CORRIDOR", "floor": 0, "position": {"x": 320, "y": 220, "map_x": 320, "map_y": 220}, "capacity": 90, "sensors": []},
    {"node_id": "n_juncC_gf", "label": "Central Junction GF", "type": "JUNCTION", "floor": 0, "position": {"x": 420, "y": 150, "map_x": 420, "map_y": 150}, "capacity": 65, "sensors": []},
])

# A third independent stair/exit path is included for the three-device demo.
DEMO_BUILDING_GRAPH["nodes"].extend([
    {"node_id": "n_stairC_f2", "label": "Staircase C (F2)", "type": "STAIRCASE", "floor": 2, "position": {"x": 960, "y": 390, "map_x": 960, "map_y": 390}, "capacity": 60, "throughput_per_minute": 12, "sensors": []},
    {"node_id": "n_stairC_f1", "label": "Staircase C (F1)", "type": "STAIRCASE", "floor": 1, "position": {"x": 960, "y": 390, "map_x": 960, "map_y": 390}, "capacity": 60, "throughput_per_minute": 12, "sensors": []},
    {"node_id": "n_stairC_gf", "label": "Staircase C (GF)", "type": "STAIRCASE", "floor": 0, "position": {"x": 620, "y": 300, "map_x": 620, "map_y": 300}, "capacity": 60, "throughput_per_minute": 12, "sensors": []},
    {"node_id": "n_exitC", "label": "Exit C (South)", "type": "EXIT", "floor": 0, "position": {"x": 850, "y": 300, "map_x": 850, "map_y": 300}, "capacity": 200, "throughput_per_minute": 12, "sensors": []},
    {"node_id": "n_assemblyC", "label": "Assembly Ground C", "type": "ASSEMBLY_POINT", "floor": 0, "position": {"x": 1080, "y": 300, "map_x": 1080, "map_y": 300}, "capacity": 500, "throughput_per_minute": 30, "sensors": []},
])

DEMO_BUILDING_GRAPH["edges"].extend([
    # Floor 2 resilient loop.
    {"edge_id": "e_203_corrC_f2", "from_node": "n_203", "to_node": "n_corrC_f2", "type": "DOOR", "distance_m": 7, "traversal_time_s": 6},
    {"edge_id": "e_205_corrB_f2", "from_node": "n_205", "to_node": "n_corrB", "type": "DOOR", "distance_m": 7, "traversal_time_s": 6},
    {"edge_id": "e_corrA_corrC_f2", "from_node": "n_corrA", "to_node": "n_corrC_f2", "type": "CORRIDOR", "distance_m": 12, "traversal_time_s": 10},
    {"edge_id": "e_corrC_corrB_f2", "from_node": "n_corrC_f2", "to_node": "n_corrB", "type": "CORRIDOR", "distance_m": 12, "traversal_time_s": 10},
    {"edge_id": "e_corrC_juncC_f2", "from_node": "n_corrC_f2", "to_node": "n_juncC_f2", "type": "CORRIDOR", "distance_m": 14, "traversal_time_s": 11},
    # The cross-corridor bypass feeds Staircase B. Keeping this separate from
    # Staircase A makes a Junction F2 closure visibly reroute to Exit B.
    {"edge_id": "e_juncC_stairB_f2", "from_node": "n_juncC_f2", "to_node": "n_stairB_f2", "type": "CORRIDOR", "distance_m": 18, "traversal_time_s": 14},
    {"edge_id": "e_juncC_stairC_f2", "from_node": "n_juncC_f2", "to_node": "n_stairC_f2", "type": "CORRIDOR", "distance_m": 22, "traversal_time_s": 17, "throughput_per_minute": 12},
    {"edge_id": "e_stairC_f2_f1", "from_node": "n_stairC_f2", "to_node": "n_stairC_f1", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 2, "floor_to": 1, "throughput_per_minute": 12},
    {"edge_id": "e_stairC_f1_gf", "from_node": "n_stairC_f1", "to_node": "n_stairC_gf", "type": "STAIRCASE", "distance_m": 8, "traversal_time_s": 12, "floor_change": True, "floor_from": 1, "floor_to": 0, "throughput_per_minute": 12},
    {"edge_id": "e_stairC_gf_exitC", "from_node": "n_stairC_gf", "to_node": "n_exitC", "type": "CORRIDOR", "distance_m": 20, "traversal_time_s": 16, "throughput_per_minute": 12},
    {"edge_id": "e_exitC_assemblyC", "from_node": "n_exitC", "to_node": "n_assemblyC", "type": "WALKWAY", "distance_m": 50, "traversal_time_s": 40, "throughput_per_minute": 20},
    # Floor 1 loop joins both stair cores.
    {"edge_id": "e_101_corrA_f1", "from_node": "n_101", "to_node": "n_corrA_f1", "type": "DOOR", "distance_m": 7, "traversal_time_s": 6},
    {"edge_id": "e_102_corrB_f1", "from_node": "n_102", "to_node": "n_corrB_f1", "type": "DOOR", "distance_m": 7, "traversal_time_s": 6},
    {"edge_id": "e_corrA_corrB_f1", "from_node": "n_corrA_f1", "to_node": "n_corrB_f1", "type": "CORRIDOR", "distance_m": 14, "traversal_time_s": 11},
    {"edge_id": "e_corrA_juncC_f1", "from_node": "n_corrA_f1", "to_node": "n_juncC_f1", "type": "CORRIDOR", "distance_m": 16, "traversal_time_s": 13},
    {"edge_id": "e_corrB_juncC_f1", "from_node": "n_corrB_f1", "to_node": "n_juncC_f1", "type": "CORRIDOR", "distance_m": 16, "traversal_time_s": 13},
    {"edge_id": "e_juncC_stairA_f1", "from_node": "n_juncC_f1", "to_node": "n_stairA_f1", "type": "CORRIDOR", "distance_m": 18, "traversal_time_s": 14},
    {"edge_id": "e_juncC_stairB_f1", "from_node": "n_juncC_f1", "to_node": "n_stairB_f1", "type": "CORRIDOR", "distance_m": 18, "traversal_time_s": 14},
    # Ground-floor loop reaches both exits and both stairs.
    {"edge_id": "e_001_corrA_gf", "from_node": "n_001", "to_node": "n_corrA_gf", "type": "DOOR", "distance_m": 6, "traversal_time_s": 5},
    {"edge_id": "e_002_corrB_gf", "from_node": "n_002", "to_node": "n_corrB_gf", "type": "DOOR", "distance_m": 6, "traversal_time_s": 5},
    {"edge_id": "e_corrA_corrB_gf", "from_node": "n_corrA_gf", "to_node": "n_corrB_gf", "type": "CORRIDOR", "distance_m": 12, "traversal_time_s": 10},
    {"edge_id": "e_corrA_juncC_gf", "from_node": "n_corrA_gf", "to_node": "n_juncC_gf", "type": "CORRIDOR", "distance_m": 12, "traversal_time_s": 10},
    {"edge_id": "e_corrB_juncC_gf", "from_node": "n_corrB_gf", "to_node": "n_juncC_gf", "type": "CORRIDOR", "distance_m": 12, "traversal_time_s": 10},
    {"edge_id": "e_juncC_exitA_gf", "from_node": "n_juncC_gf", "to_node": "n_exitA", "type": "CORRIDOR", "distance_m": 16, "traversal_time_s": 13},
    {"edge_id": "e_juncC_exitB_gf", "from_node": "n_juncC_gf", "to_node": "n_exitB", "type": "CORRIDOR", "distance_m": 16, "traversal_time_s": 13},
])


# Global registry instance
twin_registry = DigitalTwinRegistry()
