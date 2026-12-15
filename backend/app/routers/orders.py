from datetime import date
import json
import secrets
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from ..audit import record_audit
from ..deps import AdminUser, CurrentUser, Db, ManagerUser
from ..models import (Customer, InventoryMovement, Notification, Order, OrderItem, OrderStatusEvent,
    OrderStockReturn, OrderStockReturnItem, RepairAssignmentHistory, RepairPartUsage, Transaction, User, Product,
    ServiceOrderDetail, ServicePricingRule, Document)
from ..schemas import (
    AssignedRepairOut, OrderAssignmentIn, OrderIn, OrderOut, OrderStatusIn,
    OrderWorkerStatusIn, RepairAssignmentOut, OrderPaymentIn, RepairPartUsageIn, TransactionOut, OrderReturnIn,
    ServicePricingRuleIn, ServicePricingRuleOut, ServiceDetailsUpdateIn,
)

router = APIRouter(prefix='/orders', tags=['operations'])

STATUS_TRANSITIONS = {
    'received': {'accepted', 'rejected', 'cancelled'},
    'accepted': {'diagnosing', 'in_progress', 'blocked', 'cancelled'},
    'diagnosing': {'in_progress', 'waiting_for_parts', 'repair_completed', 'blocked', 'cancelled'},
    'in_progress': {'waiting_for_parts', 'quality_check', 'repair_completed', 'blocked', 'cancelled'},
    'waiting_for_parts': {'diagnosing', 'in_progress', 'blocked', 'cancelled'},
    'repair_completed': {'quality_check', 'in_progress'},
    'quality_check': {'ready_for_delivery', 'in_progress'},
    'ready_for_delivery': {'delivered'},
    'delivered': set(), 'rejected': set(), 'cancelled': set(),
    'blocked': {'diagnosing', 'in_progress', 'cancelled'},
    # Support existing records already on the earlier workflow.
    'awaiting_approval': {'in_progress', 'ready', 'repair_completed', 'cancelled'},
    'ready': {'completed', 'ready_for_delivery', 'cancelled'},
    'completed': set(),
}
WORKER_TRANSITIONS = {
    key: value - {'cancelled', 'blocked'} for key, value in STATUS_TRANSITIONS.items()
}
# Existing repairs already marked blocked can still be resumed, but a worker
# cannot move a repair into the blocked state.
WORKER_TRANSITIONS['blocked'] = {'diagnosing', 'in_progress'}
SERVICE_WORKER_TRANSITIONS = {
    'received': {'accepted'},
    'accepted': {'in_progress', 'blocked'},
    'in_progress': {'quality_check', 'blocked'},
    'quality_check': {'repair_completed', 'in_progress'},
    'repair_completed': {'ready_for_delivery'},
    'ready_for_delivery': {'delivered'},
    'blocked': {'in_progress'},
}
CUSTOMER_STATUS_MESSAGES = {
    'received': 'Your device has been checked in.',
    'accepted': 'A technician has accepted the repair.',
    'diagnosing': 'A technician is diagnosing your device.',
    'in_progress': 'Repair work is in progress.',
    'waiting_for_parts': 'The repair is waiting for required parts.',
    'repair_completed': 'Repair work is complete and will be checked.',
    'quality_check': 'Your device is undergoing a quality check.',
    'ready_for_delivery': 'Your device is ready for collection.',
    'delivered': 'Your device has been returned.',
    'blocked': 'The repair is delayed. We will share an update.',
    'rejected': 'The assigned technician could not accept this repair. The business will follow up.',
    'cancelled': 'The repair has been cancelled.',
    'awaiting_approval': 'Repair work is awaiting review.',
    'ready': 'Your device is ready for collection.',
    'completed': 'Repair work is complete.',
}
CUSTOMER_STATUS_LABELS = {
    'received': 'Repair received', 'accepted': 'Repair accepted', 'diagnosing': 'Diagnosis started',
    'in_progress': 'Repair in progress', 'waiting_for_parts': 'Waiting for parts',
    'repair_completed': 'Repair completed', 'quality_check': 'Quality check',
    'ready_for_delivery': 'Ready for collection', 'delivered': 'Delivered',
    'blocked': 'Repair delayed', 'rejected': 'Assignment declined', 'cancelled': 'Repair cancelled',
    'awaiting_approval': 'Awaiting review', 'ready': 'Ready for collection', 'completed': 'Repair completed',
}
SERVICE_STATUS_MESSAGES = {
    'received': 'Your service request has been received.',
    'accepted': 'A team member has accepted your service request.',
    'diagnosing': 'A team member is reviewing your service request.',
    'in_progress': 'Work on your service request is in progress.',
    'quality_check': 'Your work is in review or quality check.',
    'repair_completed': 'The requested work is complete.',
    'ready_for_delivery': 'Your service is ready for delivery or collection.',
    'delivered': 'Your service has been delivered.',
    'blocked': 'Your service is delayed. We will share an update.',
    'cancelled': 'Your service request has been cancelled.',
}


def _validate_worker(db, worker_id):
    if worker_id is None:
        return None
    worker = db.get(User, worker_id)
    if worker is None or not worker.is_active or worker.role != 'employee':
        raise HTTPException(422, 'Select an active worker account.')
    return worker


def _notify(db, recipient_id, actor, order, event_type, message):
    if recipient_id and recipient_id != actor.id:
        db.add(Notification(user_id=recipient_id, actor_id=actor.id, order_id=order.id,
                            event_type=event_type, message=message[:240]))


def _notify_customer(db, actor, order, event_type, message):
    if order.customer_id is None:
        return
    account_ids = db.scalars(select(User.id).where(
        User.customer_id == order.customer_id, User.role == 'customer', User.is_active.is_(True)
    )).all()
    for account_id in account_ids:
        _notify(db, account_id, actor, order, event_type, message)


def _admins(db):
    return db.scalars(select(User).where(User.role.in_(['super_admin', 'manager']), User.is_active.is_(True))).all()


def _event_data(event):
    return {
        'id': event.id, 'from_status': event.from_status, 'to_status': event.to_status,
        'note': event.note, 'event_type': event.event_type,
        'customer_visible': event.customer_visible, 'customer_message': event.customer_message,
        'created_at': event.created_at,
    }


def _assignment_data(db, order_id):
    rows = db.execute(
        select(RepairAssignmentHistory, User.full_name)
        .outerjoin(User, User.id == RepairAssignmentHistory.worker_id)
        .where(RepairAssignmentHistory.order_id == order_id)
        .order_by(RepairAssignmentHistory.assigned_at, RepairAssignmentHistory.id)
    ).all()
    return [{
        'id': item.id, 'worker_id': item.worker_id, 'worker_name': worker_name,
        'assigned_by_id': item.assigned_by_id, 'assigned_at': item.assigned_at,
        'unassigned_at': item.unassigned_at, 'note': item.note,
    } for item, worker_name in rows]


def _repair_data(db, order, include_history=False):
    customer = db.get(Customer, order.customer_id) if order.customer_id else None
    events = db.scalars(
        select(OrderStatusEvent).where(OrderStatusEvent.order_id == order.id)
        .order_by(OrderStatusEvent.created_at, OrderStatusEvent.id)
    ).all()
    return {
        'id': order.id, 'order_number': order.order_number, 'service_type': order.service_type,
        'repair_tracking_token': order.repair_tracking_token,
        'status': order.status, 'description': order.description, 'customer_id': order.customer_id,
        'customer_name': customer.name if customer else None,
        'customer_phone': customer.phone if customer else None,
        'customer_email': customer.email if customer else None,
        'customer_address': customer.address if customer else None,
        'assigned_at': db.scalar(select(RepairAssignmentHistory.assigned_at).where(
            RepairAssignmentHistory.order_id == order.id,
            RepairAssignmentHistory.unassigned_at.is_(None),
        ).order_by(RepairAssignmentHistory.assigned_at.desc()).limit(1)),
        'device_name': order.device_name, 'device_model': order.device_model,
        'serial_number': order.serial_number, 'reported_issue': order.reported_issue,
        'repair_diagnosis': order.repair_diagnosis,
        'repair_parts_used': order.repair_parts_used,
        'repair_test_results': order.repair_test_results,
        'repair_photos': [{'id': photo.id, 'name': photo.original_name} for photo in db.scalars(select(Document).where(
            Document.order_id == order.id, Document.bucket == 'repair-images'
        ).order_by(Document.created_at, Document.id)).all()],
        'priority': order.priority, 'additional_instructions': order.additional_instructions,
        'total_amount': order.total_amount, 'advance_payment_amount': order.advance_payment_amount,
        'advance_payment_method': order.advance_payment_method,
        'due_date': order.due_date, 'created_at': order.created_at,
        'service_details': order.service_details,
        'events': [_event_data(event) for event in events],
        'assignments': _assignment_data(db, order.id) if include_history else [],
    }


def _record_status(order, status, note, customer_message, db, user):
    previous = order.status
    order.status = status
    default_message = (CUSTOMER_STATUS_MESSAGES.get(status, 'Your repair status has been updated.')
                       if order.service_type == 'repair' else
                       SERVICE_STATUS_MESSAGES.get(status, 'Your service request status has been updated.'))
    public_message = (customer_message or '').strip() or default_message
    db.add(OrderStatusEvent(
        order_id=order.id, actor_id=user.id, from_status=previous, to_status=status,
        note=note.strip(), event_type='status', customer_visible=True,
        customer_message=public_message,
    ))
    record_audit(db, user, 'status_change', 'repair_order' if order.service_type == 'repair' else 'order',
                 order.id, {'from': previous, 'to': status, 'note': note.strip()})
    return public_message


def _record_assignment(order, worker, user, db, note):
    previous_id = order.assigned_to_id
    if previous_id == (worker.id if worker else None):
        return False
    current = db.scalar(select(RepairAssignmentHistory).where(
        RepairAssignmentHistory.order_id == order.id,
        RepairAssignmentHistory.unassigned_at.is_(None),
    ).order_by(RepairAssignmentHistory.assigned_at.desc()).limit(1))
    if current:
        from ..models import now_utc
        current.unassigned_at = now_utc()
    order.assigned_to_id = worker.id if worker else None
    db.flush()
    db.add(OrderStatusEvent(
        order_id=order.id, actor_id=user.id, from_status=order.status, to_status=order.status,
        note=note, event_type='assignment', customer_visible=True,
        customer_message=(f'A worker has been assigned to your {order.service_type.replace("_", " ")} service.'
                          if worker else 'Your service assignment is being updated.'),
    ))
    if worker:
        db.add(RepairAssignmentHistory(order_id=order.id, worker_id=worker.id,
                                       assigned_by_id=user.id, note=note))
        _notify(db, worker.id, user, order, 'assigned', f'Repair assigned to you: {order.order_number}')
    if previous_id:
        previous = db.get(User, previous_id)
        if previous:
            _notify(db, previous.id, user, order, 'reassigned', f'Repair reassigned: {order.order_number}')
    _notify_customer(db, user, order, 'repair_assigned', f'A technician has been assigned to {order.order_number}.')
    record_audit(db, user, 'assign', 'repair_order' if order.service_type == 'repair' else 'service_order', order.id,
                 {'from_user_id': previous_id, 'to_user_id': order.assigned_to_id})
    return True


def _fulfill_order_items(order: Order, db, user: User):
    for item in order.items:
        reference = f'order-{order.id}-fulfilled-item-{item.id}'
        previous = db.scalar(select(InventoryMovement).where(InventoryMovement.reference == reference))
        if previous:
            if previous.quantity_delta != -item.quantity:
                raise HTTPException(409, 'Fulfillment stock reference conflicts with saved inventory history.')
            continue
        product = db.scalar(select(Product).where(Product.id == item.product_id).with_for_update())
        if product is None or not product.is_active:
            raise HTTPException(409, f'Product {item.product_id} is no longer available for fulfillment.')
        if product.quantity < item.quantity:
            raise HTTPException(409, f'Not enough stock to fulfill {item.quantity} units of {product.name}.')
        old_quantity = product.quantity
        product.quantity -= item.quantity
        db.add(InventoryMovement(product_id=product.id, quantity_delta=-item.quantity,
            reason=f'Order fulfilled · {order.order_number}', unit_cost=product.purchase_price,
            reference=reference, created_by_id=user.id))
        if old_quantity > product.reorder_level >= product.quantity:
            recipients = db.scalars(select(User).where(User.role.in_(['super_admin', 'manager']),
                                                        User.is_active.is_(True))).all()
            for recipient in recipients:
                db.add(Notification(user_id=recipient.id, actor_id=user.id, event_type='low_stock',
                    order_id=order.id,
                    message=f'Low stock after order {order.order_number}: {product.name} has {product.quantity} remaining.'))


def _return_order_items(order: Order, payload: OrderReturnIn, db, user: User):
    requested = {line.order_item_id: line.quantity for line in payload.items}
    previous = db.scalar(select(OrderStockReturn).where(
        OrderStockReturn.order_id == order.id, OrderStockReturn.reference == payload.reference.strip()))
    if previous:
        rows = db.scalars(select(OrderStockReturnItem).where(OrderStockReturnItem.return_id == previous.id)).all()
        saved = {row.order_item_id: row.quantity for row in rows}
        if saved != requested:
            raise HTTPException(409, 'This return reference was already used with different quantities.')
        return {'id': previous.id, 'reference': previous.reference, 'replayed': True}
    order_lines = {line.id: line for line in order.items}
    if not set(requested).issubset(order_lines):
        raise HTTPException(422, 'A return line does not belong to this order.')
    fulfillment_refs = {f'order-{order.id}-fulfilled-item-{item_id}' for item_id in requested}
    fulfilled = set(db.scalars(select(InventoryMovement.reference).where(
        InventoryMovement.reference.in_(fulfillment_refs))).all())
    if fulfilled != fulfillment_refs:
        raise HTTPException(409, 'Only fulfilled order items can be returned to stock.')
    prior_returned_rows = db.execute(select(OrderStockReturnItem.order_item_id,
        func.coalesce(func.sum(OrderStockReturnItem.quantity), 0)).join(
        OrderStockReturn, OrderStockReturn.id == OrderStockReturnItem.return_id)
        .where(OrderStockReturn.order_id == order.id).group_by(OrderStockReturnItem.order_item_id)).all()
    prior_returned = {item_id: int(quantity) for item_id, quantity in prior_returned_rows}
    for item_id, quantity in requested.items():
        if prior_returned.get(item_id, 0) + quantity > order_lines[item_id].quantity:
            raise HTTPException(422, 'Returned quantity cannot exceed the quantity fulfilled.')
    returned = OrderStockReturn(order_id=order.id, reference=payload.reference.strip(),
                                reason=payload.reason.strip(), created_by_id=user.id)
    db.add(returned)
    db.flush()
    for item_id, quantity in requested.items():
        line = order_lines[item_id]
        product = db.scalar(select(Product).where(Product.id == line.product_id).with_for_update())
        if product is None:
            raise HTTPException(409, 'The returned product is unavailable in the catalog.')
        product.quantity += quantity
        db.add(OrderStockReturnItem(return_id=returned.id, order_item_id=item_id, quantity=quantity))
        db.add(InventoryMovement(product_id=product.id, quantity_delta=quantity,
            reason=f'Customer return · {order.order_number}: {payload.reason.strip()}',
            unit_cost=product.purchase_price,
            reference=f'order-return-{order.id}-{returned.id}-{item_id}', created_by_id=user.id))
    record_audit(db, user, 'return_stock', 'order', order.id,
                 {'return_id': returned.id, 'reference': returned.reference, 'items': requested})
    return {'id': returned.id, 'reference': returned.reference, 'replayed': False}


@router.get('', response_model=list[OrderOut])
def list_orders(db: Db, user: CurrentUser, service_type: str | None = None,
                status_filter: str | None = None, limit: int = Query(100, ge=1, le=500)):
    query = select(Order).order_by(Order.created_at.desc()).limit(limit)
    if user.role == 'employee':
        query = query.where(Order.assigned_to_id == user.id)
    elif user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and assigned workers can access orders.')
    if service_type:
        query = query.where(Order.service_type == service_type)
    if status_filter:
        query = query.where(Order.status == status_filter)
    return db.scalars(query).all()


@router.get('/assigned-to-me', response_model=list[AssignedRepairOut])
def assigned_repairs(db: Db, user: CurrentUser):
    if user.role != 'employee':
        raise HTTPException(403, 'This queue is for worker accounts.')
    assigned = db.scalars(select(Order).where(
        Order.assigned_to_id == user.id
    ).order_by(Order.due_date.asc().nulls_last(), Order.created_at.desc())).all()
    return [_repair_data(db, order) for order in assigned]


@router.get('/service-pricing', response_model=list[ServicePricingRuleOut])
def list_service_pricing(db: Db, user: CurrentUser, service_type: str | None = None):
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Not authorized to view service pricing.')
    query = select(ServicePricingRule).where(ServicePricingRule.is_active.is_(True)).order_by(
        ServicePricingRule.service_type, ServicePricingRule.name)
    if service_type:
        query = query.where(ServicePricingRule.service_type == service_type)
    return db.scalars(query).all()


@router.post('/service-pricing', response_model=ServicePricingRuleOut, status_code=201)
def create_service_pricing(payload: ServicePricingRuleIn, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can configure service prices.')
    existing = db.scalar(select(ServicePricingRule).where(
        ServicePricingRule.service_type == payload.service_type,
        ServicePricingRule.name == payload.name.strip()))
    if existing:
        raise HTTPException(409, 'A price rule with this name already exists for the service.')
    rule = ServicePricingRule(**payload.model_dump(exclude={'name'}), name=payload.name.strip(), updated_by_id=user.id)
    db.add(rule); db.flush()
    record_audit(db, user, 'create', 'service_pricing_rule', rule.id,
                 {'service_type': rule.service_type, 'name': rule.name, 'unit_price': str(rule.unit_price)})
    db.commit(); db.refresh(rule)
    return rule


@router.patch('/service-pricing/{rule_id}', response_model=ServicePricingRuleOut)
def update_service_pricing(rule_id: int, payload: ServicePricingRuleIn, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can configure service prices.')
    rule = db.get(ServicePricingRule, rule_id)
    if rule is None:
        raise HTTPException(404, 'Service pricing rule not found.')
    if rule.service_type != payload.service_type:
        raise HTTPException(422, 'A pricing rule cannot be changed to a different service type.')
    rule.name = payload.name.strip(); rule.unit_label = payload.unit_label
    rule.unit_price = payload.unit_price; rule.is_active = payload.is_active; rule.updated_by_id = user.id
    record_audit(db, user, 'update', 'service_pricing_rule', rule.id,
                 {'unit_price': str(rule.unit_price), 'is_active': rule.is_active})
    db.commit(); db.refresh(rule)
    return rule


@router.patch('/{order_id}/service-details')
def update_service_details(order_id: int, payload: ServiceDetailsUpdateIn, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if order is None or order.service_type not in {'printing', 'form_filling'}:
        raise HTTPException(404, 'Printing or form-filling service not found.')
    if user.role == 'employee' and order.assigned_to_id != user.id:
        raise HTTPException(404, 'Service order not found.')
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Not authorized to update this service.')
    detail = db.scalar(select(ServiceOrderDetail).where(ServiceOrderDetail.order_id == order.id))
    if detail is None:
        raise HTTPException(409, 'Service details have not been configured.')
    saved = json.loads(detail.details_json)
    updated = dict(payload.details)
    if order.service_type == 'printing' and any(key not in saved for key in updated):
        raise HTTPException(422, 'Printing specification fields cannot be added or replaced here.')
    if order.service_type == 'form_filling' and 'required_documents' in updated:
        new_checklist = updated['required_documents']
        allowed_names = {str(row.get('name')) for row in saved.get('required_documents', [])}
        if not isinstance(new_checklist, list) or any(
            not isinstance(row, dict) or str(row.get('name')) not in allowed_names
            or not isinstance(row.get('complete', False), bool) for row in new_checklist
        ):
            raise HTTPException(422, 'Checklist entries must match the saved required documents.')
        for row in new_checklist:
            document_id = row.get('document_id')
            if document_id is not None:
                document = db.get(Document, document_id)
                if document is None or document.order_id != order.id or document.customer_id != order.customer_id:
                    raise HTTPException(422, 'Attach a document that belongs to this customer and service order.')
        saved['required_documents'] = new_checklist
    if order.service_type == 'printing':
        saved.update(updated)
    if payload.completion_note is not None:
        detail.completion_note = payload.completion_note.strip() or None
    detail.details_json = json.dumps(saved, ensure_ascii=False)
    db.add(OrderStatusEvent(order_id=order.id, actor_id=user.id, from_status=order.status,
        to_status=order.status, note='Service checklist or specifications updated.',
        event_type='service_update', customer_visible=False))
    record_audit(db, user, 'update', 'service_order_details', detail.id,
                 {'service_type': order.service_type, 'checklist_updated': order.service_type == 'form_filling'})
    db.commit(); db.refresh(detail)
    return {'order_id': order.id, 'service_type': order.service_type,
            'service_details': json.loads(detail.details_json), 'completion_note': detail.completion_note}


@router.get('/{order_id}/service-details')
def get_service_details(order_id: int, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if order is None or order.service_type not in {'printing', 'form_filling'}:
        raise HTTPException(404, 'Printing or form-filling service not found.')
    if user.role == 'employee' and order.assigned_to_id != user.id:
        raise HTTPException(404, 'Service order not found.')
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Not authorized to view internal service details.')
    detail = db.scalar(select(ServiceOrderDetail).where(ServiceOrderDetail.order_id == order.id))
    if detail is None:
        raise HTTPException(404, 'Service specifications not found.')
    events = db.scalars(select(OrderStatusEvent).where(OrderStatusEvent.order_id == order.id)
        .order_by(OrderStatusEvent.created_at, OrderStatusEvent.id)).all()
    return {'order_id': order.id, 'service_type': order.service_type,
        'service_details': json.loads(detail.details_json), 'completion_note': detail.completion_note,
        'events': [_event_data(row) for row in events]}


@router.get('/repairs/{order_id}/details', response_model=AssignedRepairOut)
def repair_details(order_id: int, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can view repair history.')
    order = db.get(Order, order_id)
    if order is None or order.service_type != 'repair':
        raise HTTPException(404, 'Repair job not found.')
    return _repair_data(db, order, include_history=True)


@router.post('', response_model=OrderOut, status_code=201)
def create_order(payload: OrderIn, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can create orders.')
    if payload.idempotency_key:
        existing = db.scalar(select(Order).where(Order.idempotency_key == payload.idempotency_key))
        if existing is not None:
            same_customer = existing.customer_id == payload.customer_id
            if payload.customer_details is not None and existing.customer_id is not None:
                saved_customer = db.get(Customer, existing.customer_id)
                same_customer = bool(saved_customer and saved_customer.email == payload.customer_details.email
                                     and saved_customer.name == payload.customer_details.name)
            saved_items = {item.product_id: (item.quantity, item.unit_price, item.discount_amount, item.tax_rate)
                           for item in existing.items}
            requested_items = {item.product_id: (item.quantity, item.unit_price, item.discount_amount, item.tax_rate)
                               for item in payload.items}
            same_service_details = existing.service_details == payload.service_details
            if payload.service_details is not None:
                same_service_details = bool(same_service_details and existing.service_job
                                            and existing.service_job.pricing_rule_id == payload.pricing_rule_id)
            if not (same_customer and existing.service_type == payload.service_type
                    and existing.description == payload.description
                    and (payload.service_details is not None or existing.total_amount == payload.total_amount)
                    and existing.assigned_to_id == payload.assigned_to_id
                    and same_service_details
                    and saved_items == requested_items):
                raise HTTPException(409, 'This order key was already used for different order details.')
            return existing
    if payload.customer_id is not None and db.get(Customer, payload.customer_id) is None:
        raise HTTPException(404, 'Customer not found. Search and select an existing customer profile.')
    if payload.customer_details is not None and payload.service_type != 'repair':
        raise HTTPException(422, 'Inline customer creation is only available when creating a repair.')
    if payload.service_type == 'repair' and payload.customer_id is None and payload.customer_details is None:
        raise HTTPException(422, 'Select an existing customer or enter new customer details.')
    if payload.service_type == 'repair' and payload.assigned_to_id is None:
        raise HTTPException(422, 'Select a worker to assign this repair.')
    if payload.service_details is not None and (payload.customer_id is None or payload.assigned_to_id is None):
        raise HTTPException(422, 'Select a CRM customer and an active employee for this service.')
    if payload.customer_details and payload.customer_details.email and db.scalar(
        select(Customer.id).where(func.lower(Customer.email) == payload.customer_details.email.lower())
    ):
        raise HTTPException(409, 'A customer with this email already exists. Search and select that profile.')
    worker = _validate_worker(db, payload.assigned_to_id)
    service_price = payload.total_amount
    pricing_rule = None
    billable_units = 1
    if payload.service_details is not None:
        pricing_rule = db.get(ServicePricingRule, payload.pricing_rule_id)
        if pricing_rule is None or not pricing_rule.is_active or pricing_rule.service_type != payload.service_type:
            raise HTTPException(422, 'Select an active price rule for this service type.')
        if payload.service_type == 'printing':
            billable_units = int(payload.service_details['page_count']) * int(payload.service_details['copies'])
        service_price = (pricing_rule.unit_price * billable_units).quantize(Decimal('0.01'))
        if payload.advance_payment_amount > service_price:
            raise HTTPException(422, 'Advance payment cannot exceed the calculated service charge.')
    for line in payload.items:
        product = db.scalar(select(Product).where(Product.id == line.product_id).with_for_update())
        if product is None or not product.is_active:
            raise HTTPException(404, f'Active product {line.product_id} was not found.')
        if product.quantity < line.quantity:
            raise HTTPException(422, f'Not enough stock for {product.name}; available quantity is {product.quantity}.')

    customer_id = payload.customer_id
    if payload.customer_details is not None:
        customer = Customer(**payload.customer_details.model_dump())
        db.add(customer); db.flush(); customer_id = customer.id
        record_audit(db, user, 'create', 'customer', customer.id, {'source': 'repair_creation'})
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None or not customer.is_active:
            raise HTTPException(422, 'Select an active customer profile.')

    order_data = payload.model_dump(exclude={'customer_details', 'customer_id', 'assigned_to_id', 'items', 'service_details', 'pricing_rule_id'})
    order_data['total_amount'] = service_price
    order = Order(order_number=f'CP-{uuid4().hex[:10].upper()}',
                  repair_tracking_token=secrets.token_urlsafe(32) if payload.service_type == 'repair' else None,
                  customer_id=customer_id,
                  assigned_to_id=None, **order_data)
    db.add(order); db.flush()
    for line in payload.items:
        tax_amount, line_total = line.calculated_total()
        db.add(OrderItem(order_id=order.id, product_id=line.product_id, quantity=line.quantity,
            unit_price=line.unit_price, discount_amount=line.discount_amount, tax_rate=line.tax_rate,
            tax_amount=tax_amount, line_total=line_total))
    if pricing_rule is not None and payload.service_details is not None:
        db.add(ServiceOrderDetail(order_id=order.id, pricing_rule_id=pricing_rule.id,
            billable_units=billable_units, unit_price=pricing_rule.unit_price,
            details_json=json.dumps(payload.service_details, ensure_ascii=False)))
    db.flush()
    db.add(OrderStatusEvent(
        order_id=order.id, actor_id=user.id, from_status=None, to_status=order.status,
        note='Repair received.' if order.service_type == 'repair' else 'Order received.',
        event_type='status', customer_visible=True,
        customer_message=CUSTOMER_STATUS_MESSAGES['received'] if order.service_type == 'repair' else None,
    ))
    if worker:
        _record_assignment(order, worker, user, db, 'Initial worker assignment.')
        if order.service_type == 'repair':
            _notify_customer(db, user, order, 'repair_registered', f'Repair {order.order_number} has been registered.')
    if order.advance_payment_amount > 0:
        db.add(Transaction(
            kind='income', amount=order.advance_payment_amount, currency='INR',
            description=f'Advance payment for {order.order_number}', customer_id=order.customer_id,
            order_id=order.id, payment_method=order.advance_payment_method, status='settled',
            cash_effective=True, occurred_on=date.today(),
            idempotency_key=f'order-advance-{order.order_number}', created_by_id=user.id,
        ))
        record_audit(db, user, 'record_advance_payment', 'service_order', order.id,
                     {'amount': str(order.advance_payment_amount), 'method': order.advance_payment_method})
    invoice_balance = order.total_amount - order.advance_payment_amount
    if invoice_balance > 0:
        db.add(Transaction(
            kind='income', amount=invoice_balance, currency='INR',
            description=f'Outstanding balance for {order.order_number}',
            customer_id=order.customer_id, order_id=order.id, status='pending',
            cash_effective=False, occurred_on=date.today(), due_on=order.due_date,
            idempotency_key=f'order-invoice-{order.order_number}', created_by_id=user.id,
        ))
    record_audit(db, user, 'create', 'repair_order' if order.service_type == 'repair' else 'order',
                 order.id, {'order_number': order.order_number})
    db.commit(); db.refresh(order)
    return order


@router.post('/{order_id}/payments', response_model=TransactionOut, status_code=201)
def record_order_payment(order_id: int, payload: OrderPaymentIn, db: Db, user: ManagerUser):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Order not found.')
    key = f'order-payment-{payload.idempotency_key}'
    existing = db.scalar(select(Transaction).where(Transaction.idempotency_key == key))
    if existing:
        if existing.order_id != order.id or existing.amount != payload.amount or existing.payment_method != payload.payment_method:
            raise HTTPException(409, 'This payment key was already used for a different payment.')
        return existing
    total = order.total_amount
    paid = order.advance_payment_amount
    balance = total - paid
    if total <= 0 or payload.amount > balance:
        raise HTTPException(422, 'Payment cannot exceed the order balance.')
    invoice_key = f'order-invoice-{order.order_number}'
    invoice = db.scalar(select(Transaction).where(Transaction.idempotency_key == invoice_key))
    if invoice is None and balance > 0:
        invoice = Transaction(
            kind='income', amount=balance, currency='INR',
            description=f'Outstanding balance for {order.order_number}',
            customer_id=order.customer_id, order_id=order.id, status='pending',
            cash_effective=False, occurred_on=date.today(), due_on=order.due_date,
            idempotency_key=invoice_key, created_by_id=user.id,
        )
        db.add(invoice)
        db.flush()
    new_balance = balance - payload.amount
    payment = Transaction(
        kind='income', amount=payload.amount, currency='INR',
        description=f'Payment for {order.order_number}', customer_id=order.customer_id,
        order_id=order.id, payment_method=payload.payment_method, status='settled',
        cash_effective=True, occurred_on=date.today(),
        idempotency_key=key, created_by_id=user.id,
    )
    order.advance_payment_amount = paid + payload.amount
    order.advance_payment_method = payload.payment_method
    if invoice is not None:
        invoice.amount = new_balance
        invoice.status = 'pending' if new_balance > 0 else 'settled'
    db.add(payment)
    db.flush()
    record_audit(db, user, 'record_payment', 'order', order.id,
                 {'transaction_id': payment.id, 'amount': str(payload.amount), 'payment_method': payload.payment_method})
    db.commit()
    db.refresh(payment)
    return payment


@router.post('/{order_id}/returns', status_code=201)
def return_order_stock(order_id: int, payload: OrderReturnIn, db: Db, user: ManagerUser):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, 'Order not found.')
    if order.status not in {'delivered', 'completed'}:
        raise HTTPException(409, 'Only a fulfilled order can return items to stock.')
    result = _return_order_items(order, payload, db, user)
    if result['replayed']:
        return result
    db.commit()
    return result


@router.get('/{order_id}/parts')
def list_repair_parts(order_id: int, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if order is None or order.service_type != 'repair':
        raise HTTPException(404, 'Repair job not found.')
    if user.role == 'employee' and order.assigned_to_id != user.id:
        raise HTTPException(404, 'Repair job not found.')
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Not authorized to access repair parts.')
    rows = db.execute(select(RepairPartUsage, Product.name).join(Product, Product.id == RepairPartUsage.product_id)
                      .where(RepairPartUsage.order_id == order.id).order_by(RepairPartUsage.created_at)).all()
    return [{'id': item.id, 'product_id': item.product_id, 'product_name': name, 'quantity': item.quantity,
             'unit_cost': item.unit_cost, 'reference': item.reference, 'note': item.note,
             'used_by_id': item.used_by_id, 'created_at': item.created_at} for item, name in rows]


@router.post('/{order_id}/parts', status_code=201)
def use_repair_part(order_id: int, payload: RepairPartUsageIn, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if order is None or order.service_type != 'repair':
        raise HTTPException(404, 'Repair job not found.')
    if user.role == 'employee' and order.assigned_to_id != user.id:
        raise HTTPException(404, 'Repair job not found.')
    if user.role not in {'super_admin', 'manager', 'employee'}:
        raise HTTPException(403, 'Not authorized to record repair parts.')
    existing = db.scalar(select(RepairPartUsage).where(RepairPartUsage.order_id == order.id,
                                                        RepairPartUsage.reference == payload.reference))
    if existing:
        if existing.product_id != payload.product_id or existing.quantity != payload.quantity:
            raise HTTPException(409, 'This usage reference already exists with different part details.')
        return {'id': existing.id, 'order_id': existing.order_id, 'product_id': existing.product_id,
                'quantity': existing.quantity, 'reference': existing.reference, 'replayed': True}
    product = db.get(Product, payload.product_id)
    if product is None or not product.is_active:
        raise HTTPException(404, 'Inventory item not found.')
    if product.quantity < payload.quantity:
        raise HTTPException(422, 'There is not enough stock for this repair.')
    unit_cost = payload.unit_cost if payload.unit_cost is not None else product.purchase_price
    product.quantity -= payload.quantity
    movement = InventoryMovement(product_id=product.id, quantity_delta=-payload.quantity,
        reason=f'Repair parts used · {order.order_number}', unit_cost=unit_cost,
        reference=payload.reference, created_by_id=user.id)
    usage = RepairPartUsage(order_id=order.id, product_id=product.id, quantity=payload.quantity,
        unit_cost=unit_cost, reference=payload.reference, note=payload.note.strip(), used_by_id=user.id)
    db.add_all([movement, usage])
    db.flush()
    record_audit(db, user, 'consume_stock', 'repair_order', order.id,
                 {'product_id': product.id, 'quantity': payload.quantity, 'reference': payload.reference})
    db.commit()
    return {'id': usage.id, 'order_id': order.id, 'product_id': product.id, 'quantity': payload.quantity,
            'unit_cost': unit_cost, 'reference': usage.reference, 'replayed': False}


@router.patch('/{order_id}/assignment', response_model=OrderOut)
def assign_repair(order_id: int, payload: OrderAssignmentIn, db: Db, user: ManagerUser):
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Only administrators and managers can assign work.')
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Service order not found.')
    if order.status in {'delivered', 'completed', 'cancelled'}:
        raise HTTPException(409, 'Closed work cannot be reassigned.')
    worker = _validate_worker(db, payload.assigned_to_id)
    if order.assigned_to_id != (worker.id if worker else None) and worker and order.status == 'rejected':
        _record_status(order, 'received', 'Work returned to the queue after reassignment.', None, db, user)
    changed = _record_assignment(order, worker, user, db, 'Worker assignment updated.')
    if changed:
        db.commit(); db.refresh(order)
    return order


@router.patch('/{order_id}/status', response_model=OrderOut)
def update_order_status(order_id: int, payload: OrderStatusIn, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Order not found.')
    if user.role == 'employee' and order.assigned_to_id != user.id:
        raise HTTPException(404, 'Order not found.')
    if user.role == 'employee':
        raise HTTPException(403, 'Use the assigned work workflow to update this order.')
    if user.role not in {'super_admin', 'manager'}:
        raise HTTPException(403, 'Not authorized to update this order.')
    if payload.status not in STATUS_TRANSITIONS.get(order.status, set()):
        raise HTTPException(409, f"Cannot change order from '{order.status}' to '{payload.status}'.")
    public_message = _record_status(order, payload.status, payload.note, payload.customer_message, db, user)
    if payload.status in {'delivered', 'completed'}:
        _fulfill_order_items(order, db, user)
    _notify_customer(db, user, order, 'repair_status_changed', public_message)
    db.commit(); db.refresh(order)
    return order


@router.patch('/{order_id}/worker-status', response_model=AssignedRepairOut)
def update_assigned_repair_status(order_id: int, payload: OrderWorkerStatusIn, db: Db, user: CurrentUser):
    order = db.get(Order, order_id)
    if user.role != 'employee' or order is None or order.assigned_to_id != user.id:
        raise HTTPException(404, 'Assigned work order not found.')
    transitions = (SERVICE_WORKER_TRANSITIONS if order.service_type in {'printing', 'form_filling'}
                   else WORKER_TRANSITIONS)
    if payload.status not in transitions.get(order.status, set()):
        raise HTTPException(409, f"Cannot change work from '{order.status}' to '{payload.status}'.")
    if payload.status != 'accepted' and not payload.note.strip():
        raise HTTPException(422, 'Add a private work note before updating the service status.')
    if order.service_type == 'repair' and payload.status == 'repair_completed':
        completion_fields = {
            'repair_diagnosis': payload.repair_diagnosis,
            'repair_parts_used': payload.repair_parts_used,
            'repair_test_results': payload.repair_test_results,
        }
        missing = [name.replace('repair_', '').replace('_', ' ')
                   for name, value in completion_fields.items() if not (value or '').strip()]
        if missing:
            raise HTTPException(422, 'Complete the repair report fields: ' + ', '.join(missing) + '.')
        for field, value in completion_fields.items():
            setattr(order, field, value.strip())
    public_message = _record_status(order, payload.status, payload.note, payload.customer_message, db, user)
    if payload.status in {'delivered', 'completed'}:
        _fulfill_order_items(order, db, user)
    for admin in _admins(db):
        _notify(db, admin.id, user, order, 'status_changed', f'{order.order_number}: {CUSTOMER_STATUS_LABELS.get(payload.status, payload.status)}')
    _notify_customer(db, user, order, 'repair_status_changed', public_message)
    db.commit(); db.refresh(order)
    return _repair_data(db, order)
