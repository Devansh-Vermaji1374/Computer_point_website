import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import Customer, CustomerMessage, Notification, User
from app.routers import customer_messages
from app.schemas import CustomerMessageIn
from app.security import hash_password


def _user(db, email, role, customer_id=None):
    user = User(email=email, full_name=email.split('@')[0],
                password_hash=hash_password('customer-message-test-password'),
                role=role, customer_id=customer_id)
    db.add(user); db.commit(); db.refresh(user)
    return user


def test_customer_can_message_staff_and_staff_can_reply_privately(db_session):
    customer = Customer(name='Message Customer', email='message-customer@example.test')
    other_customer = Customer(name='Other Customer', email='message-other@example.test')
    db_session.add_all([customer, other_customer]); db_session.commit()
    db_session.refresh(customer); db_session.refresh(other_customer)
    customer_user = _user(db_session, 'message-customer-login@example.test', 'customer', customer.id)
    other_user = _user(db_session, 'message-other-login@example.test', 'customer', other_customer.id)
    admin = _user(db_session, 'message-admin@example.test', 'super_admin')
    manager = _user(db_session, 'message-manager@example.test', 'manager')
    worker = _user(db_session, 'message-worker@example.test', 'employee')

    sent = customer_messages.send_customer_message(
        CustomerMessageIn(message='Please tell me when my laptop will be ready.'), db_session, customer_user)
    assert sent['sender_role'] == 'customer'
    assert db_session.scalar(select(Notification.id).where(
        Notification.user_id == admin.id, Notification.event_type == 'customer_message'))
    assert db_session.scalar(select(Notification.id).where(
        Notification.user_id == manager.id, Notification.event_type == 'customer_message'))

    staff_inbox = customer_messages.staff_customer_messages(db_session, admin)
    assert len(staff_inbox) == 1 and staff_inbox[0]['customer_id'] == customer.id
    assert db_session.get(CustomerMessage, sent['id']).read_at is None
    opened = customer_messages.staff_customer_messages(db_session, manager, customer_id=customer.id)
    assert len(opened) == 1 and db_session.get(CustomerMessage, sent['id']).read_at is not None

    reply = customer_messages.reply_to_customer(customer.id,
        CustomerMessageIn(message='We expect it to be ready tomorrow.'), db_session, manager)
    assert reply['sender_role'] == 'manager'
    own_thread = customer_messages.customer_messages(db_session, customer_user)
    assert [row['message'] for row in own_thread] == [
        'Please tell me when my laptop will be ready.', 'We expect it to be ready tomorrow.']
    assert db_session.get(CustomerMessage, reply['id']).read_at is not None
    assert customer_messages.customer_messages(db_session, other_user) == []
    with pytest.raises(HTTPException) as denied:
        customer_messages.staff_customer_messages(db_session, worker)
    assert denied.value.status_code == 403


@pytest.mark.parametrize('message', ['', '   '])
def test_customer_message_rejects_blank_text(message):
    with pytest.raises(ValueError):
        CustomerMessageIn(message=message)
