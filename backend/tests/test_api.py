from datetime import date
from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.models import AuditLog,Category,Customer,Order,OrderStatusEvent,Transaction,User
from app.routers import auth,customers,orders,portal,transactions
from app.schemas import CustomerIn,CustomerOut,CustomerRepairRequestIn,LoginIn,OrderIn,OrderStatusIn,RegisterIn,TransactionIn
from app.security import hash_password

def admin_user(db):
    user=User(email='admin@example.com',full_name='Admin',password_hash=hash_password('correct-horse-battery-staple'),role='super_admin')
    db.add(user);db.commit();db.refresh(user)
    return user

def test_public_registration_creates_customer_role_and_profile(db_session):
    result=auth.register(RegisterIn(email='owner@example.com',full_name='Test Owner',password='correct-horse-battery-staple'),db_session)
    user=db_session.get(User,result.user.id)
    customer=db_session.get(Customer,user.customer_id)
    assert user.role=='customer'
    assert customer.email=='owner@example.com'

def test_customer_list_tolerates_legacy_login_identifier_but_new_email_is_validated(db_session):
    legacy=Customer(name='Legacy profile',email='user@123')
    db_session.add(legacy);db_session.commit();db_session.refresh(legacy)
    rows=customers.list_customers(db_session,admin_user(db_session),q=None,limit=100)
    assert CustomerOut.model_validate(rows[0]).email=='user@123'
    with pytest.raises(ValueError):
        CustomerIn(name='New profile',email='user@123')

def test_admin_can_create_customer_and_assign_repair_in_one_action(db_session):
    from app.routers import orders
    from app.schemas import CustomerIn
    admin=admin_user(db_session)
    worker=User(email='worker@example.com',full_name='Worker',password_hash='hashed',role='employee')
    db_session.add(worker);db_session.commit();db_session.refresh(worker)
    order=orders.create_order(OrderIn(
        service_type='repair',description='Laptop keyboard repair',assigned_to_id=worker.id,
        customer_details=CustomerIn(name='Asha Patel',email='asha@example.com',phone='9876543210'),
    ),db_session,admin)
    customer=db_session.get(Customer,order.customer_id)
    assert customer.name=='Asha Patel'
    assert customer.email=='asha@example.com' and customer.phone=='9876543210'
    assert order.assigned_to_id==worker.id

def test_finance_role_guard_rejects_customer(db_session):
    customer=User(email='customer@example.com',full_name='Customer',password_hash='hash',role='customer')
    db_session.add(customer);db_session.commit()
    from app.deps import require_roles
    with pytest.raises(HTTPException) as error:
        require_roles('super_admin')(customer)
    assert error.value.status_code==403

def test_login_rejects_wrong_password(db_session):
    auth.register(RegisterIn(email='owner@example.com',full_name='Test Owner',password='correct-horse-battery-staple'),db_session)
    with pytest.raises(HTTPException) as error:
        auth.login(LoginIn(email='owner@example.com',password='incorrect-password'),db_session)
    assert error.value.status_code==401

def test_login_returns_token_for_existing_admin(db_session):
    admin_user(db_session)
    result=auth.login(LoginIn(email='admin@example.com',password='correct-horse-battery-staple'),db_session)
    assert result.user.role=='super_admin'
    assert result.access_token

def test_customer_repair_timeline_only_returns_own_repairs(db_session):
    customer=Customer(name='Repair customer',email='user@example.invalid')
    other_customer=Customer(name='Other customer',email='other@example.invalid')
    db_session.add_all([customer,other_customer]);db_session.flush()
    user=User(email='user@example.invalid',full_name='Repair Customer',password_hash=hash_password('customer-password'),role='customer',customer_id=customer.id)
    admin=admin_user(db_session)
    own=Order(order_number='CP-OWN-REPAIR',customer_id=customer.id,service_type='repair',status='in_progress',description='Laptop repair')
    other=Order(order_number='CP-OTHER-REPAIR',customer_id=other_customer.id,service_type='repair',status='received',description='Other customer repair')
    printing=Order(order_number='CP-OWN-PRINT',customer_id=customer.id,service_type='printing',status='received',description='Customer printing order')
    db_session.add_all([user,own,other,printing]);db_session.flush()
    db_session.add_all([
        OrderStatusEvent(order_id=own.id,actor_id=admin.id,to_status='received',note='Repair received.',customer_visible=True,customer_message='Your device was checked in.'),
        OrderStatusEvent(order_id=own.id,actor_id=admin.id,from_status='received',to_status='in_progress',note='PRIVATE: Technician inspected the board.',customer_visible=True,customer_message='Repair work has started.'),
    ]);db_session.commit()
    result=portal.my_repairs(db_session,user)
    assert {row['order_number'] for row in result}=={'CP-OWN-REPAIR','CP-OWN-PRINT'}
    assert [event['to_status'] for event in result[0]['events']]==['received','in_progress']
    assert [event['customer_message'] for event in result[0]['events']]==['Your device was checked in.','Repair work has started.']
    assert all(event['note']=='' for event in result[0]['events'])

def test_repair_status_update_records_timeline_and_rejects_invalid_transition(db_session):
    admin=admin_user(db_session)
    order=Order(order_number='CP-STATUS-TEST',service_type='repair',status='received',description='Test repair')
    db_session.add(order);db_session.commit();db_session.refresh(order)
    updated=orders.update_order_status(order.id,OrderStatusIn(status='accepted'),db_session,admin)
    assert updated.status=='accepted'
    event=db_session.scalar(select(OrderStatusEvent).where(OrderStatusEvent.order_id==order.id))
    assert event.from_status=='received' and event.to_status=='accepted'
    with pytest.raises(HTTPException) as error:
        orders.update_order_status(order.id,OrderStatusIn(status='received'),db_session,admin)
    assert error.value.status_code==409

def test_admin_assigns_repair_and_worker_accepts_and_updates_it(db_session):
    from app.models import Notification
    from app.schemas import OrderIn, OrderAssignmentIn, OrderWorkerStatusIn
    admin=admin_user(db_session)
    worker=User(email='worker@example.com',full_name='Repair Worker',password_hash='hashed',role='employee')
    db_session.add(worker);db_session.commit();db_session.refresh(worker)
    created=orders.create_order(OrderIn(service_type='repair',description='Laptop battery replacement',device_name='Laptop',reported_issue='Battery drains quickly',assigned_to_id=worker.id,total_amount=Decimal('12500'),customer_details=CustomerIn(name='Repair Customer',email='repair@example.com',phone='9876543210')),db_session,admin)
    assert len(created.repair_tracking_token)>=40
    assigned=orders.assigned_repairs(db_session,worker)
    assert [item['order_number'] for item in assigned]==[created.order_number]
    assert db_session.scalar(select(Notification).where(Notification.user_id==worker.id,Notification.order_id==created.id))
    accepted=orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='accepted'),db_session,worker)
    assert accepted['status']=='accepted'
    with pytest.raises(HTTPException) as blocked_error:
        orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='blocked',note='Blocked'),db_session,worker)
    assert blocked_error.value.status_code==409
    with pytest.raises(HTTPException) as error:
        orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='ready',note='Done'),db_session,worker)
    assert error.value.status_code==409
    diagnosing=orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='diagnosing',note='PRIVATE diagnosis: swollen battery.'),db_session,worker)
    assert diagnosing['status']=='diagnosing'
    orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='in_progress',note='PRIVATE work note: replacement underway.',customer_message='We identified a battery issue and have started the repair.'),db_session,worker)
    with pytest.raises(HTTPException) as missing_report:
        orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='repair_completed',note='Repair complete.'),db_session,worker)
    assert missing_report.value.status_code==422
    finished=orders.update_assigned_repair_status(created.id,OrderWorkerStatusIn(status='repair_completed',note='PRIVATE completion note: battery replaced and charge test passed.',customer_message='Repair complete. The device passed its charging test.',repair_diagnosis='Battery cell had failed.',repair_parts_used='Replacement battery, one unit.',repair_test_results='Charged to 100% and passed a 20-minute load test.'),db_session,worker)
    assert finished['status']=='repair_completed'
    assert [event['to_status'] for event in finished['events']]==['received','received','accepted','diagnosing','in_progress','repair_completed']
    linked=auth.register(RegisterIn(email='repair@example.com',full_name='Repair Customer',password='correct-horse-battery-staple'),db_session)
    customer_user=db_session.get(User,linked.user.id)
    assert customer_user.customer_id==created.customer_id
    timeline=portal.my_repairs(db_session,customer_user)
    assert [event['to_status'] for event in timeline[0]['events']][-4:]==['accepted','diagnosing','in_progress','repair_completed']
    assert 'PRIVATE' not in ' '.join(event['customer_message'] or '' for event in timeline[0]['events'])
    assert 'PRIVATE' not in ' '.join(event['note'] for event in timeline[0]['events'])
    tracked=portal.public_repair_tracking(created.repair_tracking_token,db_session)
    assert tracked['order_number']==created.order_number
    assert tracked['completion_report']['diagnosis']=='Battery cell had failed.'
    assert 'PRIVATE' not in str(tracked)
    assert 'customer_email' not in tracked and 'serial_number' not in tracked
    other=User(email='other-worker@example.com',full_name='Other Worker',password_hash='hashed',role='employee')
    db_session.add(other);db_session.commit()
    assert orders.assigned_repairs(db_session,other)==[]

def test_customer_request_is_assigned_to_worker_and_updates_both_timelines(db_session):
    from app.models import Notification
    from app.schemas import OrderAssignmentIn, OrderWorkerStatusIn
    admin=admin_user(db_session)
    customer=customers.create_customer(CustomerIn(name='Portal Repair Customer',email='portal-repair@example.com'),db_session,admin)
    registered=auth.register(RegisterIn(email='portal-repair@example.com',full_name='Portal Repair Customer',password='correct-horse-battery-staple'),db_session)
    customer_user=db_session.get(User,registered.user.id)
    worker=User(email='portal-worker@example.com',full_name='Portal Worker',password_hash='hashed',role='employee')
    db_session.add(worker);db_session.commit();db_session.refresh(worker)

    order=portal.create_repair_request(CustomerRepairRequestIn(device_name='Laptop',device_model='Model X',reported_issue='The screen does not turn on.'),db_session,customer_user)
    assert order.customer_id==customer.id and order.assigned_to_id is None and order.status=='received'
    assert len(order.repair_tracking_token)>=40
    assert db_session.scalar(select(Notification).where(Notification.user_id==admin.id,Notification.order_id==order.id))
    assert orders.assigned_repairs(db_session,worker)==[]

    orders.assign_repair(order.id,OrderAssignmentIn(assigned_to_id=worker.id),db_session,admin)
    assert [row['id'] for row in orders.assigned_repairs(db_session,worker)]==[order.id]
    for status,note in [('accepted','Accepted for service.'),('diagnosing','Inspection started.'),('in_progress','Repair underway.')]:
        updated=orders.update_assigned_repair_status(order.id,OrderWorkerStatusIn(status=status,note=note,customer_message=f'{status} update'),db_session,worker)
    updated=orders.update_assigned_repair_status(order.id,OrderWorkerStatusIn(status='repair_completed',note='Screen cable replaced and tested.',customer_message='Repair complete; display and touch tests passed.',repair_diagnosis='Display cable connection failed.',repair_parts_used='Display cable, one unit.',repair_test_results='Display and touch tests passed.'),db_session,worker)
    assert updated['status']=='repair_completed'
    timeline=portal.my_repairs(db_session,customer_user)
    assert timeline[0]['status']=='repair_completed'
    assert [event['to_status'] for event in timeline[0]['events']][-4:]==['accepted','diagnosing','in_progress','repair_completed']
    assert 'Inspection started.' not in ' '.join(event['customer_message'] or '' for event in timeline[0]['events'])
    assert timeline[0]['repair_tracking_token']==order.repair_tracking_token
    assert portal.public_repair_tracking(order.repair_tracking_token,db_session)['status']=='repair_completed'


def test_duplicate_registration_is_rejected(db_session):
    payload=RegisterIn(email='owner@example.com',full_name='Test Owner',password='correct-horse-battery-staple')
    auth.register(payload,db_session)
    with pytest.raises(HTTPException) as error:auth.register(payload,db_session)
    assert error.value.status_code==409

def test_financial_records_are_decimal_audited_and_idempotent(db_session):
    user=admin_user(db_session)
    payload=TransactionIn(kind='income',amount=Decimal('100.10'),description='Print order payment',occurred_on=date.today(),idempotency_key='payment-001')
    first=transactions.create_transaction(payload,db_session,user)
    second=transactions.create_transaction(payload,db_session,user)
    assert first.id==second.id
    assert first.amount==Decimal('100.10')
    assert db_session.query(AuditLog).filter_by(entity_type='transaction').count()==1
    summary=transactions.dashboard_financial(db_session,user,date.today(),date.today())
    assert summary.revenue_accrual==Decimal('100.10')
    assert summary.cash_inflows==Decimal('100.10')

def test_pending_income_is_not_cash(db_session):
    user=admin_user(db_session)
    payload=TransactionIn(kind='income',amount=Decimal('75.00'),description='Invoice due',status='pending',occurred_on=date.today())
    created=transactions.create_transaction(payload,db_session,user)
    assert created.cash_effective is False
    summary=transactions.dashboard_financial(db_session,user,date.today(),date.today())
    assert summary.revenue_accrual==Decimal('75.00')
    assert summary.cash_inflows==Decimal('0')
    assert summary.outstanding_collections==Decimal('75.00')

def test_profit_uses_direct_cost_classification_and_reversal(db_session):
    user=admin_user(db_session)
    direct=Category(name='Repair components',kind='expense',classification='direct')
    operating=Category(name='Rent',kind='expense',classification='operating')
    income=Category(name='Repair service',kind='income',classification='operating')
    db_session.add_all([direct,operating,income]);db_session.commit()
    transactions.create_transaction(TransactionIn(kind='income',amount=Decimal('100.00'),description='Repair',category_id=income.id,occurred_on=date.today()),db_session,user)
    transactions.create_transaction(TransactionIn(kind='expense',amount=Decimal('20.00'),description='Parts',category_id=direct.id,occurred_on=date.today()),db_session,user)
    transactions.create_transaction(TransactionIn(kind='expense',amount=Decimal('10.00'),description='Rent',category_id=operating.id,occurred_on=date.today()),db_session,user)
    summary=transactions.dashboard_financial(db_session,user,date.today(),date.today())
    assert summary.gross_profit==Decimal('80.00')
    assert summary.net_profit_before_tax==Decimal('70.00')
    part=db_session.query(Transaction).filter_by(description='Parts').one()
    reversal=transactions.reverse_transaction(part.id,db_session,user)
    summary=transactions.dashboard_financial(db_session,user,date.today(),date.today())
    assert reversal.reversal_of_id==part.id
    assert summary.gross_profit==Decimal('100.00')
    assert summary.net_profit_before_tax==Decimal('90.00')
