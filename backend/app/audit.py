import json
from sqlalchemy.orm import Session
from .models import AuditLog, User

def record_audit(db: Session, actor: User | None, action: str, entity_type: str, entity_id: int | str, detail: dict | None = None) -> None:
    db.add(AuditLog(actor_id=actor.id if actor else None, action=action, entity_type=entity_type, entity_id=str(entity_id), detail=json.dumps(detail or {}, sort_keys=True)))
