import secrets
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, text
from ..audit import record_audit
from ..deps import CurrentUser, Db
from ..models import Customer, Document, Notification, Order, OrderStatusEvent, Transaction, User
from ..schemas import CustomerOut, CustomerRepairRequestIn, OrderOut, RepairTimelineOut, TransactionOut

router=APIRouter(prefix='/portal',tags=['customer portal'])

def require_customer(user:User):
    if user.role!='customer' or user.customer_id is None:
        raise HTTPException(403,'A linked customer account is required.')
    return user.customer_id

@router.get('/track/{tracking_token}')
def public_repair_tracking(tracking_token: str, db: Db):
    """Public QR capability page: return only customer-safe repair information."""
    if db.bind and db.bind.dialect.name == 'postgresql':
        db.execute(text("select set_config('app.public_tracking_token', :token, true)"),
                   {'token': tracking_token})
    order = db.scalar(select(Order).where(
        Order.repair_tracking_token == tracking_token,
        Order.service_type == 'repair',
    ))
    if order is None:
        raise HTTPException(404, 'Repair tracking link not found.')
    events = db.scalars(select(OrderStatusEvent).where(
        OrderStatusEvent.order_id == order.id,
        OrderStatusEvent.customer_visible.is_(True),
    ).order_by(OrderStatusEvent.created_at, OrderStatusEvent.id)).all()
    photos = db.scalars(select(Document).where(
        Document.order_id == order.id, Document.bucket == 'repair-images'
    ).order_by(Document.created_at, Document.id)).all()
    photo_links = []
    if photos:
        try:
            from .files import storage_client
            storage = storage_client().storage.from_('repair-images')
            for photo in photos:
                result = storage.create_signed_url(photo.object_path, 3600)
                signed_url = result.get('signedURL') or result.get('signedUrl')
                if signed_url:
                    photo_links.append({'label': photo.original_name, 'url': signed_url})
        except Exception:
            # Tracking text remains available even when optional image storage
            # is temporarily offline or not configured.
            photo_links = []
    return {
        'order_number': order.order_number,
        'device_name': order.device_name,
        'device_model': order.device_model,
        'status': order.status,
        'received_at': order.created_at,
        'due_date': order.due_date,
        'events': [{
            'to_status': event.to_status,
            'event_type': event.event_type,
            'customer_message': event.customer_message or 'Your repair status has been updated.',
            'created_at': event.created_at,
        } for event in events],
        'photos': photo_links,
        'completion_report': ({
            'diagnosis': order.repair_diagnosis,
            'parts_used': order.repair_parts_used,
            'test_results': order.repair_test_results,
        } if order.status in {'repair_completed', 'quality_check', 'ready_for_delivery', 'delivered'}
           and order.repair_diagnosis else None),
    }

@router.get('/profile',response_model=CustomerOut)
def profile(db:Db,user:CurrentUser):
    customer_id=require_customer(user)
    customer=db.get(Customer,customer_id)
    if customer is None:raise HTTPException(404,'Customer profile not found.')
    return customer

@router.get('/orders',response_model=list[OrderOut])
def my_orders(db:Db,user:CurrentUser,limit:int=Query(100,ge=1,le=200)):
    customer_id=require_customer(user)
    return db.scalars(select(Order).where(Order.customer_id==customer_id).order_by(Order.created_at.desc()).limit(limit)).all()

@router.get('/orders/{order_id}',response_model=OrderOut)
def my_order(order_id:int,db:Db,user:CurrentUser):
    customer_id=require_customer(user)
    order=db.scalar(select(Order).where(Order.id==order_id,Order.customer_id==customer_id))
    if order is None:raise HTTPException(404,'Order not found.')
    return order

@router.get('/repairs',response_model=list[RepairTimelineOut])
def my_repairs(db:Db,user:CurrentUser,limit:int=100):
    if not 1<=limit<=200:raise HTTPException(422,'Limit must be between 1 and 200.')
    customer_id=require_customer(user)
    orders=db.scalars(
        select(Order).where(Order.customer_id==customer_id)
        .order_by(Order.created_at.desc()).limit(limit)
    ).all()
    result=[]
    for order in orders:
        events=db.scalars(
            select(OrderStatusEvent).where(
                OrderStatusEvent.order_id==order.id,
                OrderStatusEvent.customer_visible.is_(True),
            )
            .order_by(OrderStatusEvent.created_at,OrderStatusEvent.id)
        ).all()
        timeline=[{
            'id':event.id,'from_status':event.from_status,'to_status':event.to_status,
            'note':'','event_type':event.event_type,'customer_visible':True,
            'customer_message':event.customer_message or (
                'A worker has been assigned to your service.' if event.event_type=='assignment'
                else 'Your service status has been updated.'
            ),'created_at':event.created_at,
        } for event in events]
        if not timeline:
            timeline=[{
                'id':0,'from_status':None,'to_status':'received',
                'note':'','event_type':'status','customer_visible':True,
                'customer_message':'Your service request has been received.',
                'created_at':order.created_at,
            }]
        result.append({
            'id':order.id,'order_number':order.order_number,'service_type':order.service_type,
            'repair_tracking_token':order.repair_tracking_token,
            'status':order.status,'description':order.description,
            'device_name':order.device_name,'device_model':order.device_model,
            'reported_issue':order.reported_issue,'priority':order.priority,
            'repair_diagnosis':order.repair_diagnosis,'repair_parts_used':order.repair_parts_used,
            'repair_test_results':order.repair_test_results,
            'repair_photos':[{'id':photo.id,'name':photo.original_name} for photo in db.scalars(select(Document).where(
                Document.order_id==order.id,Document.bucket=='repair-images'
            ).order_by(Document.created_at,Document.id)).all()],
            'total_amount':order.total_amount,'advance_payment_amount':order.advance_payment_amount,
            'advance_payment_method':order.advance_payment_method,
            'due_date':order.due_date,'created_at':order.created_at,
            'events':timeline,
            'service_details':order.service_details,
        })
    return result

@router.post('/repairs', response_model=OrderOut, status_code=201)
def create_repair_request(payload: CustomerRepairRequestIn, db: Db, user: CurrentUser):
    customer_id = require_customer(user)
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise HTTPException(403, 'Your customer profile is inactive. Contact the business for help.')
    order = Order(
        order_number=f'CP-{uuid4().hex[:10].upper()}', customer_id=customer_id,
        service_type='repair', status='received', description=f"Repair request · {payload.device_name.strip()}",
        repair_tracking_token=secrets.token_urlsafe(32),
        device_name=payload.device_name.strip(), device_model=(payload.device_model or '').strip() or None,
        serial_number=(payload.serial_number or '').strip() or None,
        reported_issue=payload.reported_issue.strip(), total_amount=0, priority='normal',
    )
    db.add(order)
    db.flush()
    db.add(OrderStatusEvent(
        order_id=order.id, actor_id=user.id, from_status=None, to_status='received',
        note='Customer submitted a repair request.', event_type='status', customer_visible=True,
        customer_message='Your repair request has been received. The business will review it and assign a technician.',
    ))
    record_audit(db, user, 'customer_repair_request', 'repair_order', order.id,
                 {'device_name': order.device_name})
    staff = db.scalars(select(User).where(
        User.role.in_(['super_admin', 'manager']), User.is_active.is_(True)
    )).all()
    for member in staff:
        db.add(Notification(
            user_id=member.id, actor_id=user.id, order_id=order.id,
            event_type='repair_request', message=f'New customer repair request {order.order_number}',
        ))
    db.commit()
    db.refresh(order)
    return order

@router.get('/payments',response_model=list[TransactionOut])
def my_payments(db:Db,user:CurrentUser,limit:int=Query(100,ge=1,le=200)):
    require_customer(user)
    raise HTTPException(403,'Customer portal access is limited to the profile and repair timelines.')
