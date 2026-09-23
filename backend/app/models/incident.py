import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import String, Float, Boolean, Text, DateTime, ForeignKey, BigInteger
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
