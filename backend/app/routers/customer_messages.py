from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..audit import record_audit
from ..deps import CurrentUser, Db, ManagerUser
from ..models import Customer, CustomerMessage, Notification, User
from ..schemas import CustomerMessageIn, CustomerMessageOut

router = APIRouter(tags=['customer communication'])


def _serialize(db: Db, row: CustomerMessage) -> dict:
    customer = db.get(Customer, row.customer_id)
    sender = db.get(User, row.sender_user_id)
    return {
        'id': row.id,
        'customer_id': row.customer_id,
        'customer_name': customer.name if customer else 'Former customer',
        'customer_email': customer.email if customer else None,
        'sender_user_id': row.sender_user_id,
        'sender_name': sender.full_name if sender else 'Former user',
        'sender_role': sender.role if sender else 'former_user',
        'message': row.message,
        'read_at': row.read_at,
        'created_at': row.created_at,
    }


def _customer_id(user: User) -> int:
    if user.role != 'customer' or user.customer_id is None:
        raise HTTPException(403, 'A linked customer account is required.')
    return user.customer_id


def _require_staff(user: User) -> None:
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can access customer conversations.')


def _mark_incoming_read(db: Db, customer_id: int, reader: User) -> None:
    rows = db.scalars(select(CustomerMessage).where(
        CustomerMessage.customer_id == customer_id,
        CustomerMessage.sender_user_id != reader.id,
        CustomerMessage.read_at.is_(None),
    )).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.read_at = now
    if rows:
        db.commit()


@router.get('/portal/messages', response_model=list[CustomerMessageOut])
def customer_messages(db: Db, user: CurrentUser, limit: int = 200):
    if not 1 <= limit <= 500:
        raise HTTPException(422, 'Limit must be between 1 and 500.')
    customer_id = _customer_id(user)
    rows = db.scalars(select(CustomerMessage).where(
        CustomerMessage.customer_id == customer_id
    ).order_by(CustomerMessage.created_at, CustomerMessage.id).limit(limit)).all()
    _mark_incoming_read(db, customer_id, user)
    return [_serialize(db, row) for row in rows]


@router.post('/portal/messages', response_model=CustomerMessageOut, status_code=201)
def send_customer_message(payload: CustomerMessageIn, db: Db, user: CurrentUser):
    customer_id = _customer_id(user)
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise HTTPException(404, 'Active customer profile not found.')
    row = CustomerMessage(customer_id=customer_id, sender_user_id=user.id, message=payload.message)
    db.add(row)
    db.flush()
    for staff in db.scalars(select(User).where(
        User.role.in_(['super_admin', 'manager']), User.is_active.is_(True)
    )).all():
        if staff.id != user.id:
            db.add(Notification(user_id=staff.id, actor_id=user.id, event_type='customer_message',
                message=f'New message from {customer.name}: {payload.message[:170]}'))
    record_audit(db, user, 'send', 'customer_message', row.id)
    db.commit()
    db.refresh(row)
    return _serialize(db, row)


@router.get('/customer-messages', response_model=list[CustomerMessageOut])
def staff_customer_messages(
    db: Db,
    user: ManagerUser,
    customer_id: int | None = None,
    limit: int = 500,
):
    _require_staff(user)
    if not 1 <= limit <= 1000:
        raise HTTPException(422, 'Limit must be between 1 and 1000.')
    query = select(CustomerMessage).order_by(CustomerMessage.created_at.desc(), CustomerMessage.id.desc())
    if customer_id is not None:
        if db.get(Customer, customer_id) is None:
            raise HTTPException(404, 'Customer not found.')
        query = query.where(CustomerMessage.customer_id == customer_id)
        rows = db.scalars(query.limit(limit)).all()
        _mark_incoming_read(db, customer_id, user)
        rows.reverse()
        return [_serialize(db, row) for row in rows]
    return [_serialize(db, row) for row in db.scalars(query.limit(limit)).all()]


@router.post('/customer-messages/{customer_id}', response_model=CustomerMessageOut, status_code=201)
def reply_to_customer(customer_id: int, payload: CustomerMessageIn, db: Db, user: ManagerUser):
    _require_staff(user)
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise HTTPException(404, 'Active customer profile not found.')
    row = CustomerMessage(customer_id=customer_id, sender_user_id=user.id, message=payload.message)
    db.add(row)
    record_audit(db, user, 'reply', 'customer_message', customer_id)
    db.commit()
    db.refresh(row)
    return _serialize(db, row)
