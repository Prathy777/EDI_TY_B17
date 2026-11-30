"""Operator history, audit trail, and export endpoints."""
import csv
import io
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import require_security_or_admin
from app.database import get_db
from app.models.incident import AuditLog, EvacuationAllocation, EvacuationSession, Incident
from app.models.user import User

router = APIRouter(prefix="/operator", tags=["operator"])


@router.get("/history")
async def operator_history(building_id: str, limit: int = Query(100, ge=1, le=500),
                           _: User = Depends(require_security_or_admin), db: AsyncSession = Depends(get_db)):
    incidents = (await db.execute(select(Incident).where(Incident.building_id == building_id)
                                  .order_by(desc(Incident.reported_at)).limit(limit))).scalars().all()
    sessions = (await db.execute(select(EvacuationSession).where(EvacuationSession.building_id == building_id)
                                 .order_by(desc(EvacuationSession.started_at)).limit(limit))).scalars().all()
    allocations = (await db.execute(select(EvacuationAllocation).where(EvacuationAllocation.building_id == building_id)
                                    .order_by(desc(EvacuationAllocation.created_at)).limit(limit))).scalars().all()
    return {
        "incidents": [{"id": str(i.id), "type": i.type, "severity": i.severity, "state": i.state,
                       "origin_node": i.origin_node, "reported_at": i.reported_at.isoformat(),
                       "confirmed_at": i.confirmed_at.isoformat() if i.confirmed_at else None,
                       "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
                       "description": i.description,
                       "drill": any(source.get("type") == "DRILL" for source in (i.sources or []))} for i in incidents],
        "evacuations": [{"id": str(s.id), "incident_id": str(s.incident_id) if s.incident_id else None,
                         "user_id": str(s.user_id), "start_node": s.start_node, "target_node": s.target_node,
                         "status": s.status, "started_at": s.started_at.isoformat(),
                         "safe_at": s.safe_at.isoformat() if s.safe_at else None} for s in sessions],
        "allocations": [{"incident_id": str(a.incident_id), "version": a.assignment_version,
                         "requested": a.occupants_requested, "assigned": a.occupants_assigned,
                         "feasible": a.feasible, "created_at": a.created_at.isoformat()} for a in allocations],
    }


@router.get("/audit")
async def audit_history(building_id: str, limit: int = Query(200, ge=1, le=1000),
                        _: User = Depends(require_security_or_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).where(AuditLog.building_id == building_id)
                             .order_by(desc(AuditLog.timestamp)).limit(limit))).scalars().all()
    return [{"id": r.id, "timestamp": r.timestamp.isoformat(), "actor_type": r.actor_type,
             "actor_id": r.actor_id, "action": r.action, "incident_id": str(r.incident_id) if r.incident_id else None,
             "details": r.details or {}} for r in rows]


@router.get("/report.csv")
async def export_report(building_id: str, _: User = Depends(require_security_or_admin), db: AsyncSession = Depends(get_db)):
    data = await operator_history(building_id, 500, _, db)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["record_type", "id", "incident_id", "status", "origin_or_start", "target", "timestamp", "detail"])
    for item in data["incidents"]:
        writer.writerow(["drill" if item["drill"] else "incident", item["id"], item["id"], item["state"], item["origin_node"], "", item["reported_at"], f'{item["type"]} {item["severity"]}: {item["description"] or ""}'])
    for item in data["evacuations"]:
        writer.writerow(["evacuation", item["id"], item["incident_id"], item["status"], item["start_node"], item["target_node"], item["started_at"], f'safe_at={item["safe_at"] or ""}'])
    for item in data["allocations"]:
        writer.writerow(["allocation", "", item["incident_id"], "feasible" if item["feasible"] else "infeasible", "", "", item["created_at"], f'v{item["version"]}: {item["assigned"]}/{item["requested"]}'])
    out.seek(0)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="resq-report-{building_id}.csv"'})
