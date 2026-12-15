from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select

from ..deps import FinanceUser, ManagerUser, Db
from ..models import Customer, Order, Transaction
from ..routers.transactions import dashboard_financial

router = APIRouter(prefix='/analytics', tags=['analytics'])


@router.get('/business')
def business_analytics(
    db: Db,
    user: FinanceUser,
    from_date: date = Query(default_factory=lambda: date.today() - timedelta(days=29)),
    to_date: date = Query(default_factory=date.today),
):
    if to_date < from_date:
        raise HTTPException(422, 'to_date must be on or after from_date.')
    financial = dashboard_financial(db, user, from_date, to_date).model_dump()
    services = db.execute(
        select(Order.service_type, func.count(Order.id), func.coalesce(func.sum(Order.total_amount), 0))
        .where(Order.created_at >= from_date, Order.created_at < to_date + timedelta(days=1))
        .group_by(Order.service_type).order_by(func.count(Order.id).desc())
    ).all()
    statuses = db.execute(
        select(Order.status, func.count(Order.id))
        .where(Order.created_at >= from_date, Order.created_at < to_date + timedelta(days=1))
        .group_by(Order.status).order_by(Order.status)
    ).all()
    period_orders = select(Order.id).where(
        Order.created_at >= from_date, Order.created_at < to_date + timedelta(days=1)
    ).subquery()
    order_count = db.scalar(select(func.count()).select_from(period_orders)) or 0
    completed_count = db.scalar(select(func.count(Order.id)).where(
        Order.created_at >= from_date, Order.created_at < to_date + timedelta(days=1),
        Order.status.in_(['completed', 'delivered']),
    )) or 0
    active_repairs = db.scalar(select(func.count(Order.id)).where(
        Order.created_at >= from_date, Order.created_at < to_date + timedelta(days=1),
        Order.service_type == 'repair', Order.status.not_in(['completed', 'delivered', 'cancelled', 'rejected']),
    )) or 0
    return {
        **financial,
        'order_count': order_count,
        'completed_count': completed_count,
        'active_count': max(order_count - completed_count, 0),
        'active_repairs': active_repairs,
        'service_mix': [{'service_type': service, 'order_count': count, 'order_value': total} for service, count, total in services],
        'orders_by_status': [{'status': status, 'order_count': count} for status, count in statuses],
    }


@router.get('/customers')
def customer_insights(
    db: Db,
    _user: ManagerUser,
    q: str | None = None,
    limit: int = Query(200, ge=1, le=500),
):
    query = select(Customer).where(Customer.is_active.is_(True)).order_by(Customer.name).limit(limit)
    if q:
        pattern = f'%{q.strip()}%'
        query = query.where(or_(Customer.name.ilike(pattern), Customer.email.ilike(pattern), Customer.phone.ilike(pattern)))
    customers = db.scalars(query).all()
    result = []
    for customer in customers:
        repairs = db.scalar(select(func.count(Order.id)).where(Order.customer_id == customer.id, Order.service_type == 'repair')) or 0
        spend = db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.customer_id == customer.id, Transaction.kind == 'income', Transaction.status == 'settled')) or 0
        latest = db.scalar(select(func.max(Order.created_at)).where(Order.customer_id == customer.id))
        result.append({'id': customer.id, 'name': customer.name, 'email': customer.email,
                       'phone': customer.phone, 'repair_count': repairs,
                       'settled_revenue': spend, 'last_service': latest})
    return result
