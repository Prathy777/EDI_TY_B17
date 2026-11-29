import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, Float, Boolean, Text, DateTime, ForeignKey, BigInteger, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    building_id: Mapped[str] = mapped_column(String(64), ForeignKey("buildings.id"), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False)  # FIRE | SMOKE | GAS_LEAK | ...
    severity: Mapped[str] = mapped_column(String(32), nullable=False)  # LOW | MEDIUM | HIGH | CRITICAL
    state: Mapped[str] = mapped_column(String(32), default="REPORTED")
    # REPORTED | UNDER_VERIFICATION | CONFIRMED | ACTIVE | CONTROLLED | RESOLVED | REJECTED
    origin_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    affected_nodes: Mapped[list] = mapped_column(JSONB, default=list)
    affected_edges: Mapped[list] = mapped_column(JSONB, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    sources: Mapped[list] = mapped_column(JSONB, default=list)  # list of {type, id, confidence}
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location_description: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    photo_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    reported_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    verified_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    building: Mapped["Building"] = relationship("Building", back_populates="incidents")
    reporter: Mapped[Optional["User"]] = relationship("User", foreign_keys=[reported_by])
    verifier: Mapped[Optional["User"]] = relationship("User", foreign_keys=[verified_by])
    evacuation_sessions: Mapped[list["EvacuationSession"]] = relationship("EvacuationSession", back_populates="incident")

    def __repr__(self) -> str:
        return f"<Incident id={self.id} type={self.type} state={self.state}>"


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sensor_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    building_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("buildings.id"), nullable=True)
    node_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sensor_type: Mapped[str] = mapped_column(String(32), nullable=False)  # SMOKE | TEMPERATURE | GAS | ...
    value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    raw_payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    alert: Mapped[bool] = mapped_column(Boolean, default=False)
    alert_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    actor_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # IOT_SENSOR | USER | ADMIN | SYSTEM
    actor_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    building_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("buildings.id"), nullable=True)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=True)
    details: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action}>"


class EvacuationSession(Base):
    __tablename__ = "evacuation_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=True)
    building_id: Mapped[str] = mapped_column(String(64), ForeignKey("buildings.id"), nullable=False)
    start_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    current_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    route_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="EVACUATING")  # EVACUATING | SAFE | LOST
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    safe_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    incident: Mapped[Optional["Incident"]] = relationship("Incident", back_populates="evacuation_sessions")


class RoomOccupancy(Base):
    """Configured capacity and estimated occupancy for a room graph node."""
    __tablename__ = "room_occupancies"
    __table_args__ = (UniqueConstraint("building_id", "node_id", name="uq_room_occupancy_building_node"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(String(64), ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    maximum_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    current_occupancy: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="ADMIN_ESTIMATE")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class EvacuationAssignment(Base):
    """Authoritative route allocation, one row per registered or simulated group."""
    __tablename__ = "evacuation_assignments"
    __table_args__ = (UniqueConstraint("incident_id", "assignment_version", "participant_key", name="uq_assignment_participant_version"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    building_id: Mapped[str] = mapped_column(String(64), ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    participant_key: Mapped[str] = mapped_column(String(128), nullable=False)
    simulated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_node: Mapped[str] = mapped_column(String(64), nullable=False)
    route_nodes: Mapped[list] = mapped_column(JSONB, nullable=False)
    route_instructions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    exit_node: Mapped[str] = mapped_column(String(64), nullable=False)
    assembly_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    assignment_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ASSIGNED")
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))




class EvacuationAllocation(Base):
    """Batch-level feasibility and totals for one authoritative plan version."""
    __tablename__ = "evacuation_allocations"
    __table_args__ = (UniqueConstraint("incident_id", "assignment_version", name="uq_allocation_incident_version"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    building_id: Mapped[str] = mapped_column(String(64), ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    assignment_version: Mapped[int] = mapped_column(Integer, nullable=False)
    planning_horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    occupants_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    occupants_assigned: Mapped[int] = mapped_column(Integer, nullable=False)
    registered_users_assigned: Mapped[int] = mapped_column(Integer, nullable=False)
    simulated_occupants_assigned: Mapped[int] = mapped_column(Integer, nullable=False)
    unassigned_by_origin: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    feasible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
