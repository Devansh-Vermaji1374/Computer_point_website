from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..deps import CurrentUser, Db, ManagerUser
from ..models import Customer, Notification, Order, User, WorkRequest, WorkRequestActivity
from ..schemas import (
    NotificationOut,
    WorkRequestActivityOut,
    WorkRequestComment,
    WorkRequestCreate,
    WorkRequestOut,
    WorkRequestStatusChange,
    WorkRequestUpdate,
)

router = APIRouter(tags=['work requests'])

WORKER_TRANSITIONS = {
    'new': {'accepted'},
    'accepted': {'in_progress'},
    'in_progress': {'needs_information', 'blocked', 'completed'},
    'needs_information': {'in_progress', 'blocked', 'completed'},
    'blocked': {'in_progress', 'needs_information', 'completed'},
    'completed': set(),
}


def _accessible_request(db: Session, request_id: int, user: User) -> WorkRequest:
    item = db.get(WorkRequest, request_id)
    if item is None or (user.role == 'employee' and item.assigned_to_id != user.id):
        raise HTTPException(404, 'Request not found.')
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Only administrators and workers can access requests.')
    return item


def _worker(db: Session, user_id: int | None) -> User | None:
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.role != 'employee':
        raise HTTPException(422, 'Choose an active worker account.')
    return user


def _validate_links(db: Session, customer_id: int | None, order_id: int | None) -> None:
    if customer_id is not None and db.get(Customer, customer_id) is None:
        raise HTTPException(422, 'The selected customer does not exist.')
    if order_id is not None and db.get(Order, order_id) is None:
        raise HTTPException(422, 'The selected order does not exist.')


def _activity(db: Session, item: WorkRequest, actor: User, event_type: str, note: str = '', from_status: str | None = None, to_status: str | None = None) -> WorkRequestActivity:
    entry = WorkRequestActivity(
        request_id=item.id,
        actor_id=actor.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        note=note.strip(),
    )
    db.add(entry)
    return entry


def _notify(db: Session, recipient_id: int | None, actor: User, item: WorkRequest, event_type: str, message: str) -> None:
    if recipient_id is None or recipient_id == actor.id:
        return
    db.add(Notification(user_id=recipient_id, actor_id=actor.id, request_id=item.id, event_type=event_type, message=message[:240]))


def _serialize(db: Session, item: WorkRequest, with_activity: bool = True) -> dict:
    requester = db.get(User, item.created_by_id)
    assignee = db.get(User, item.assigned_to_id) if item.assigned_to_id is not None else None
    activity = []
    if with_activity:
        entries = db.scalars(
            select(WorkRequestActivity)
            .where(WorkRequestActivity.request_id == item.id)
            .order_by(WorkRequestActivity.created_at.desc(), WorkRequestActivity.id.desc())
        ).all()
        for entry in entries:
            actor = db.get(User, entry.actor_id) if entry.actor_id is not None else None
            activity.append({
                'id': entry.id,
                'actor_id': entry.actor_id,
                'actor_name': actor.full_name if actor else 'Former user',
                'event_type': entry.event_type,
                'from_status': entry.from_status,
                'to_status': entry.to_status,
                'note': entry.note,
                'created_at': entry.created_at,
            })
    return {
        'id': item.id,
        'title': item.title,
        'description': item.description,
        'priority': item.priority,
        'status': item.status,
        'due_date': item.due_date,
        'customer_id': item.customer_id,
        'order_id': item.order_id,
        'created_by_id': item.created_by_id,
        'created_by_name': requester.full_name if requester else 'Former user',
        'assigned_to_id': item.assigned_to_id,
        'assigned_to_name': assignee.full_name if assignee else None,
        'created_at': item.created_at,
        'updated_at': item.updated_at,
        'activity': activity,
    }


@router.get('/requests', response_model=list[WorkRequestOut])
def list_requests(
    db: Db,
    user: CurrentUser,
    status: str | None = None,
    priority: str | None = None,
    assigned_to_id: int | None = None,
    due_before: date | None = None,
    limit: int = 200,
):
    if not 1 <= limit <= 500:
        raise HTTPException(422, 'Limit must be between 1 and 500.')
    query = select(WorkRequest).order_by(WorkRequest.due_date.asc().nulls_last(), WorkRequest.created_at.desc()).limit(limit)
    if user.role == 'employee':
        query = query.where(WorkRequest.assigned_to_id == user.id)
    elif user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and workers can access requests.')
    if status:
        query = query.where(WorkRequest.status == status)
    if priority:
        query = query.where(WorkRequest.priority == priority)
    if assigned_to_id is not None and user.role in {'super_admin', 'manager'}:
        query = query.where(WorkRequest.assigned_to_id == assigned_to_id)
    if due_before is not None:
        query = query.where(WorkRequest.due_date <= due_before)
    return [_serialize(db, item) for item in db.scalars(query).all()]


@router.post('/requests', response_model=WorkRequestOut, status_code=201)
def create_request(payload: WorkRequestCreate, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can create requests.')
    _validate_links(db, payload.customer_id, payload.order_id)
    assignee = _worker(db, payload.assigned_to_id)
    item = WorkRequest(**payload.model_dump(), created_by_id=user.id, status='new')
    db.add(item)
    db.flush()
    _activity(db, item, user, 'created', f'Created by {user.full_name}.')
    if assignee:
        _activity(db, item, user, 'assignment', f'Assigned to {assignee.full_name}.')
        _notify(db, assignee.id, user, item, 'assigned', f'New request assigned: {item.title}')
    record_audit(db, user, 'create', 'work_request', item.id, {'assigned_to_id': item.assigned_to_id, 'priority': item.priority})
    db.commit()
    db.refresh(item)
    return _serialize(db, item)


@router.get('/requests/{request_id}', response_model=WorkRequestOut)
def get_request(request_id: int, db: Db, user: CurrentUser):
    return _serialize(db, _accessible_request(db, request_id, user))


@router.patch('/requests/{request_id}', response_model=WorkRequestOut)
def update_request(request_id: int, payload: WorkRequestUpdate, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can edit or assign requests.')
    item = db.get(WorkRequest, request_id)
    if item is None:
        raise HTTPException(404, 'Request not found.')
    if item.status == 'completed' and payload.assigned_to_id != item.assigned_to_id:
        raise HTTPException(409, 'Completed requests cannot be reassigned.')
    _validate_links(db, payload.customer_id, payload.order_id)
    new_assignee = _worker(db, payload.assigned_to_id)
    previous_assignee_id = item.assigned_to_id
    previous_assignee = db.get(User, previous_assignee_id) if previous_assignee_id is not None else None
    old_values = payload.model_dump()
    assignment_changed = previous_assignee_id != payload.assigned_to_id
    for key, value in old_values.items():
        setattr(item, key, value)
    item.updated_at = datetime.now(timezone.utc)
    if assignment_changed:
        if previous_assignee:
            _notify(db, previous_assignee.id, user, item, 'reassigned', f'Request reassigned: {item.title}')
        _activity(db, item, user, 'assignment', f'Assigned to {new_assignee.full_name}.' if new_assignee else 'Request unassigned.')
        _notify(db, new_assignee.id if new_assignee else None, user, item, 'assigned', f'Request assigned to you: {item.title}')
        record_audit(db, user, 'reassign', 'work_request', item.id, {'from_user_id': previous_assignee_id, 'to_user_id': item.assigned_to_id})
    else:
        _activity(db, item, user, 'edited', 'Request details updated.')
        record_audit(db, user, 'update', 'work_request', item.id)
    db.commit()
    db.refresh(item)
    return _serialize(db, item)


@router.patch('/requests/{request_id}/status', response_model=WorkRequestOut)
def update_request_status(request_id: int, payload: WorkRequestStatusChange, db: Db, user: CurrentUser):
    item = _accessible_request(db, request_id, user)
    if user.role != 'employee' or item.assigned_to_id != user.id:
        raise HTTPException(403, 'Only the assigned worker can update request status.')
    if payload.status not in WORKER_TRANSITIONS.get(item.status, set()):
        raise HTTPException(409, f"Cannot change request from '{item.status}' to '{payload.status}'.")
    if payload.status in {'needs_information', 'blocked', 'completed'} and not payload.note.strip():
        raise HTTPException(422, 'Add a note when requesting information, blocking, or completing a request.')
    previous = item.status
    item.status = payload.status
    item.updated_at = datetime.now(timezone.utc)
    note = payload.note.strip()
    _activity(db, item, user, 'status_change', note, previous, item.status)
    recipient_id = item.created_by_id if item.created_by_id != user.id else None
    _notify(db, recipient_id, user, item, 'status_changed', f'{item.title} is now {item.status.replace("_", " ")}')
    record_audit(db, user, 'status_change', 'work_request', item.id, {'from': previous, 'to': item.status})
    db.commit()
    db.refresh(item)
    return _serialize(db, item)


@router.post('/requests/{request_id}/comments', response_model=WorkRequestOut)
def comment_on_request(request_id: int, payload: WorkRequestComment, db: Db, user: CurrentUser):
    item = _accessible_request(db, request_id, user)
    _activity(db, item, user, 'comment', payload.note)
    recipient_id = item.assigned_to_id if user.role in {'super_admin', 'manager'} else item.created_by_id
    _notify(db, recipient_id, user, item, 'comment', f'New comment on request: {item.title}')
    record_audit(db, user, 'comment', 'work_request', item.id)
    db.commit()
    db.refresh(item)
    return _serialize(db, item)


@router.get('/notifications', response_model=list[NotificationOut])
def list_notifications(db: Db, user: CurrentUser, limit: int = 50):
    if user.role == 'customer':
        raise HTTPException(403, 'Customer portal access is limited to the profile and repair timelines.')
    if not 1 <= limit <= 200:
        raise HTTPException(422, 'Limit must be between 1 and 200.')
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(limit)).all()
    return rows


@router.post('/notifications/{notification_id}/read', response_model=NotificationOut)
def mark_notification_read(notification_id: int, db: Db, user: CurrentUser):
    if user.role == 'customer':
        raise HTTPException(403, 'Customer portal access is limited to the profile and repair timelines.')
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        raise HTTPException(404, 'Notification not found.')
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return notification


@router.post('/notifications/read-all', status_code=204)
def mark_all_notifications_read(db: Db, user: CurrentUser):
    if user.role == 'customer':
        raise HTTPException(403, 'Customer portal access is limited to the profile and repair timelines.')
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.read_at = now
    db.commit()
