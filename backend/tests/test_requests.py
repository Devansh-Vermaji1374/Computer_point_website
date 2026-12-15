from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import Notification, User, WorkRequest
from app.routers import requests as request_routes
from app.schemas import WorkRequestComment, WorkRequestCreate, WorkRequestStatusChange, WorkRequestUpdate
from app.security import hash_password


def make_user(db_session, email: str, role: str, full_name: str):
    user = User(email=email, role=role, full_name=full_name, password_hash=hash_password('a-unique-long-test-password'))
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def test_admin_can_create_assign_and_worker_only_sees_their_requests(db_session):
    admin = make_user(db_session, 'admin@example.com', 'super_admin', 'Admin')
    worker = make_user(db_session, 'worker@example.com', 'employee', 'Worker')
    other_worker = make_user(db_session, 'other@example.com', 'employee', 'Other Worker')
    created = request_routes.create_request(
        WorkRequestCreate(title='Prepare repair order', description='Check the laptop and report the fault.', priority='high', due_date=date.today() + timedelta(days=2), assigned_to_id=worker.id),
        db_session,
        admin,
    )
    assert created['status'] == 'new'
    assert created['assigned_to_id'] == worker.id
    assert created['activity'][0]['event_type'] == 'assignment'
    assert db_session.scalar(select(Notification).where(Notification.user_id == worker.id)).event_type == 'assigned'
    assert [item['id'] for item in request_routes.list_requests(db_session, worker)] == [created['id']]
    assert request_routes.list_requests(db_session, other_worker) == []
    assert [item['id'] for item in request_routes.list_requests(db_session, admin)] == [created['id']]
    with pytest.raises(HTTPException) as denied:
        request_routes.get_request(created['id'], db_session, other_worker)
    assert denied.value.status_code == 404


def test_worker_status_lifecycle_requires_reason_and_notifies_requester(db_session):
    admin = make_user(db_session, 'requester@example.com', 'super_admin', 'Requester')
    worker = make_user(db_session, 'assignee@example.com', 'employee', 'Worker')
    created = request_routes.create_request(WorkRequestCreate(title='Update printer', assigned_to_id=worker.id), db_session, admin)
    accepted = request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='accepted'), db_session, worker)
    assert accepted['status'] == 'accepted'
    started = request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='in_progress'), db_session, worker)
    assert started['status'] == 'in_progress'
    with pytest.raises(HTTPException) as missing_reason:
        request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='blocked'), db_session, worker)
    assert missing_reason.value.status_code == 422
    blocked = request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='blocked', note='Waiting for a replacement cable.'), db_session, worker)
    assert blocked['status'] == 'blocked'
    completed = request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='completed', note='Replaced the cable and verified printing.'), db_session, worker)
    assert completed['status'] == 'completed'
    assert any(n.user_id == admin.id and n.event_type == 'status_changed' for n in db_session.scalars(select(Notification)).all())
    with pytest.raises(HTTPException) as invalid_transition:
        request_routes.update_request_status(created['id'], WorkRequestStatusChange(status='in_progress'), db_session, worker)
    assert invalid_transition.value.status_code == 409


def test_admin_can_reassign_and_both_sides_can_comment(db_session):
    admin = make_user(db_session, 'owner@example.com', 'super_admin', 'Owner')
    first = make_user(db_session, 'first@example.com', 'employee', 'First Worker')
    second = make_user(db_session, 'second@example.com', 'employee', 'Second Worker')
    created = request_routes.create_request(WorkRequestCreate(title='Count inventory', assigned_to_id=first.id), db_session, admin)
    payload = WorkRequestUpdate(title='Count stock', description='Count accessories.', priority='urgent', assigned_to_id=second.id)
    updated = request_routes.update_request(created['id'], payload, db_session, admin)
    assert updated['assigned_to_id'] == second.id
    assert any(n.user_id == second.id and n.event_type == 'assigned' for n in db_session.scalars(select(Notification)).all())
    with pytest.raises(HTTPException) as denied:
        request_routes.update_request(created['id'], payload, db_session, first)
    assert denied.value.status_code in {401, 403}
    commented = request_routes.comment_on_request(created['id'], WorkRequestComment(note='Please confirm the display cables too.'), db_session, second)
    assert any(row['event_type'] == 'comment' for row in commented['activity'])
    assert any(n.user_id == admin.id and n.event_type == 'comment' for n in db_session.scalars(select(Notification)).all())


def test_worker_cannot_read_or_mark_another_users_notification(db_session):
    admin = make_user(db_session, 'notifier@example.com', 'super_admin', 'Admin')
    worker = make_user(db_session, 'notified@example.com', 'employee', 'Worker')
    other = make_user(db_session, 'stranger@example.com', 'employee', 'Stranger')
    created = request_routes.create_request(WorkRequestCreate(title='Collect order', assigned_to_id=worker.id), db_session, admin)
    notification = db_session.scalar(select(Notification).where(Notification.user_id == worker.id))
    assert request_routes.list_notifications(db_session, worker)[0].id == notification.id
    with pytest.raises(HTTPException) as denied:
        request_routes.mark_notification_read(notification.id, db_session, other)
    assert denied.value.status_code == 404
    own_read = request_routes.mark_notification_read(notification.id, db_session, worker)
    assert own_read.read_at is not None
