from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import Customer, Document, Order, OrderStatusEvent, ServiceOrderDetail, ServicePricingRule, Transaction, User
from app.routers import files, orders, portal
from app.schemas import (OrderIn, OrderPaymentIn, OrderWorkerStatusIn, ServiceDetailsUpdateIn,
                         ServicePricingRuleIn)
from app.security import hash_password


def _user(db, role, email, customer_id=None):
    row = User(email=email, full_name=email.split('@')[0], password_hash=hash_password('phase-five-test-password'),
               role=role, customer_id=customer_id)
    db.add(row); db.commit(); db.refresh(row)
    return row


def _rule(db, manager, service_type, name, unit, price):
    return orders.create_service_pricing(ServicePricingRuleIn(service_type=service_type, name=name,
        unit_label=unit, unit_price=Decimal(price)), db, manager)


def test_printing_job_pricing_assignment_lifecycle_payment_and_customer_timeline(db_session):
    customer = Customer(name='Phase 5 Print Customer', email='phase5-print@example.test')
    db_session.add(customer); db_session.commit(); db_session.refresh(customer)
    manager = _user(db_session, 'manager', 'phase5-print-manager@example.test')
    worker = _user(db_session, 'employee', 'phase5-print-worker@example.test')
    customer_user = _user(db_session, 'customer', 'phase5-print-customer@example.test', customer.id)
    rule = _rule(db_session, manager, 'printing', 'A4 mono page', 'page', '2.50')
    payload = OrderIn(service_type='printing', customer_id=customer.id, assigned_to_id=worker.id,
        description='Exam handouts', idempotency_key='phase5-print-order-001', pricing_rule_id=rule.id,
        service_details={'page_count': 10, 'copies': 2, 'color_mode': 'mono', 'paper_size': 'A4',
                         'binding': 'stapled', 'instructions': 'One set per class'})
    created = orders.create_order(payload, db_session, manager)
    retry = orders.create_order(payload, db_session, manager)
    assert created.id == retry.id and created.total_amount == Decimal('50.00')
    detail = db_session.scalar(select(ServiceOrderDetail).where(ServiceOrderDetail.order_id == created.id))
    assert detail.billable_units == 20 and detail.unit_price == Decimal('2.50')
    assert db_session.scalar(select(OrderStatusEvent).where(
        OrderStatusEvent.order_id == created.id, OrderStatusEvent.event_type == 'assignment'))

    accepted = orders.update_assigned_repair_status(created.id,
        OrderWorkerStatusIn(status='accepted'), db_session, worker)
    assert accepted['status'] == 'accepted' and accepted['service_type'] == 'printing'
    orders.update_assigned_repair_status(created.id,
        OrderWorkerStatusIn(status='in_progress', note='Print batch started',
                            customer_message='Your printing is being processed.'), db_session, worker)
    money = orders.record_order_payment(created.id, OrderPaymentIn(amount=Decimal('20'),
        payment_method='upi', idempotency_key='phase5-print-payment-001'), db_session, manager)
    replay = orders.record_order_payment(created.id, OrderPaymentIn(amount=Decimal('20'),
        payment_method='upi', idempotency_key='phase5-print-payment-001'), db_session, manager)
    assert money.id == replay.id and db_session.scalar(select(Transaction).where(
        Transaction.idempotency_key == 'order-payment-phase5-print-payment-001')).amount == Decimal('20.00')
    timeline = portal.my_repairs(db_session, customer_user)
    assert len(timeline) == 1 and timeline[0]['service_type'] == 'printing'
    assert all(row['note'] == '' for row in timeline[0]['events'])


def test_form_filling_checklist_is_assigned_and_private_documents_are_isolated(db_session):
    customer = Customer(name='Phase 5 Form Customer', email='phase5-form@example.test')
    other_customer = Customer(name='Other Form Customer', email='phase5-other@example.test')
    db_session.add_all([customer, other_customer]); db_session.commit()
    db_session.refresh(customer); db_session.refresh(other_customer)
    manager = _user(db_session, 'manager', 'phase5-form-manager@example.test')
    worker = _user(db_session, 'employee', 'phase5-form-worker@example.test')
    other_worker = _user(db_session, 'employee', 'phase5-form-other-worker@example.test')
    customer_user = _user(db_session, 'customer', 'phase5-form-customer@example.test', customer.id)
    rule = _rule(db_session, manager, 'form_filling', 'Basic application assistance', 'application', '300')
    created = orders.create_order(OrderIn(service_type='form_filling', customer_id=customer.id,
        assigned_to_id=worker.id, description='Passport application support', pricing_rule_id=rule.id,
        service_details={'application_type': 'Passport renewal', 'application_details': 'Renew adult passport',
            'required_documents': [{'name': 'Photo ID', 'complete': False},
                                   {'name': 'Address proof', 'complete': False}]}), db_session, manager)
    result = orders.update_service_details(created.id, ServiceDetailsUpdateIn(details={
        'required_documents': [{'name': 'Photo ID', 'complete': True},
                               {'name': 'Address proof', 'complete': False}]},
        completion_note='Identity checked'), db_session, worker)
    assert result['service_details']['required_documents'][0]['complete'] is True
    assert result['completion_note'] == 'Identity checked'
    with pytest.raises(HTTPException) as other_worker_access:
        orders.update_service_details(created.id, ServiceDetailsUpdateIn(details={}), db_session, other_worker)
    assert other_worker_access.value.status_code == 404

    own_doc = Document(bucket='customer-documents', object_path='own/id.pdf', original_name='id.pdf',
        content_type='application/pdf', size_bytes=3, customer_id=customer.id, order_id=created.id,
        uploaded_by_id=manager.id)
    other_doc = Document(bucket='customer-documents', object_path='other/id.pdf', original_name='other.pdf',
        content_type='application/pdf', size_bytes=3, customer_id=other_customer.id, uploaded_by_id=manager.id)
    db_session.add_all([own_doc, other_doc]); db_session.commit()
    attached = orders.update_service_details(created.id, ServiceDetailsUpdateIn(details={
        'required_documents': [{'name': 'Photo ID', 'complete': True, 'document_id': own_doc.id},
                               {'name': 'Address proof', 'complete': False}]}), db_session, worker)
    assert attached['service_details']['required_documents'][0]['document_id'] == own_doc.id
    with pytest.raises(HTTPException) as cross_customer_document:
        orders.update_service_details(created.id, ServiceDetailsUpdateIn(details={
            'required_documents': [{'name': 'Photo ID', 'complete': True, 'document_id': other_doc.id},
                                   {'name': 'Address proof', 'complete': False}]}), db_session, worker)
    assert cross_customer_document.value.status_code == 422
    assert {row['id'] for row in files.list_files(db_session, customer_user)} == {own_doc.id}
    assert {row['id'] for row in files.list_files(db_session, worker)} == {own_doc.id}
    with pytest.raises(HTTPException) as private_doc:
        files.signed_download(other_doc.id, db_session, customer_user)
    assert private_doc.value.status_code == 404


def test_service_price_rules_require_manager_permissions(db_session):
    worker = _user(db_session, 'employee', 'phase5-price-worker@example.test')
    with pytest.raises(HTTPException) as denied:
        orders.create_service_pricing(ServicePricingRuleIn(service_type='printing', name='Unauthorized',
            unit_label='page', unit_price=Decimal('1')), db_session, worker)
    assert denied.value.status_code == 403


def test_worker_can_mark_repair_completed_directly_from_diagnosing(db_session):
    customer = Customer(name='Quick Repair Customer', email='quick-repair@example.test')
    db_session.add(customer); db_session.commit(); db_session.refresh(customer)
    worker = _user(db_session, 'employee', 'quick-repair-worker@example.test')
    repair = Order(order_number='CP-QUICK-COMPLETE', service_type='repair', status='diagnosing',
        description='Simple repair finished during diagnosis', customer_id=customer.id,
        assigned_to_id=worker.id)
    db_session.add(repair); db_session.commit(); db_session.refresh(repair)

    updated = orders.update_assigned_repair_status(repair.id,
        OrderWorkerStatusIn(status='repair_completed', note='Replaced the faulty cable and tested the device.',
            customer_message='Your repair is complete and has passed testing.',
            repair_diagnosis='Faulty display cable.', repair_parts_used='Display cable, one unit.',
            repair_test_results='Display and charging tests passed.'), db_session, worker)

    assert updated['status'] == 'repair_completed'
    assert updated['events'][-1]['customer_message'] == 'Your repair is complete and has passed testing.'


@pytest.mark.parametrize('service_type,details', [
    ('printing', {'page_count': 2, 'copies': 1, 'color_mode': 'mono', 'paper_size': 'A4',
                  'binding': 'none', 'instructions': ''}),
    ('form_filling', {'application_type': 'Basic form', 'application_details': 'Complete application',
                      'required_documents': [{'name': 'Photo ID', 'complete': False}]}),
])
def test_assigned_service_can_complete_quality_check_and_delivery(db_session, service_type, details):
    customer = Customer(name=f'Phase 5 {service_type} completion',
                        email=f'phase5-{service_type}-complete@example.test')
    db_session.add(customer); db_session.commit(); db_session.refresh(customer)
    manager = _user(db_session, 'manager', f'phase5-{service_type}-manager@example.test')
    worker = _user(db_session, 'employee', f'phase5-{service_type}-worker@example.test')
    rule = _rule(db_session, manager, service_type, f'{service_type} completion rule',
                 'page' if service_type == 'printing' else 'application', '10')
    order = orders.create_order(OrderIn(service_type=service_type, customer_id=customer.id,
        assigned_to_id=worker.id, description='Completion regression', pricing_rule_id=rule.id,
        service_details=details), db_session, manager)

    for status in ('accepted', 'in_progress', 'quality_check', 'repair_completed',
                   'ready_for_delivery', 'delivered'):
        result = orders.update_assigned_repair_status(order.id,
            OrderWorkerStatusIn(status=status, note=f'Phase 5 verification: {status}',
                customer_message=f'Customer update: {status}'), db_session, worker)
        assert result['status'] == status

    assert order.status == 'delivered'
    events = db_session.scalars(select(OrderStatusEvent).where(
        OrderStatusEvent.order_id == order.id).order_by(OrderStatusEvent.id)).all()
    assert [event.to_status for event in events][-6:] == [
        'accepted', 'in_progress', 'quality_check', 'repair_completed',
        'ready_for_delivery', 'delivered']
    assert events[-1].customer_message == 'Customer update: delivered'


