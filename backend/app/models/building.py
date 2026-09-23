import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Integer, Float, Boolean, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Building(Base):
    __tablename__ = "buildings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    address: Mapped[str] = mapped_column(String(512), nullable=True)
    floors: Mapped[int] = mapped_column(Integer, default=1)
    graph_json: Mapped[dict] = mapped_column(JSONB, nullable=True)  # nodes + edges
    state_json: Mapped[dict] = mapped_column(JSONB, nullable=True)  # current DT state
    overall_status: Mapped[str] = mapped_column(String(32), default="SAFE")  # SAFE | CAUTION | EMERGENCY
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    incidents: Mapped[list["Incident"]] = relationship("Incident", back_populates="building")
    users: Mapped[list["User"]] = relationship("User", back_populates="building")

    def __repr__(self) -> str:
        return f"<Building id={self.id} name={self.name}>"
