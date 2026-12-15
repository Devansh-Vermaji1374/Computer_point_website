"""Add assigned work requests, their activity timeline, and notifications.

The original 0001 migration creates from current metadata on a fresh database,
so this revision checks for existing tables before creating them. This also
supports installations that already applied 0001/0002 before these models were
added, without touching existing application records.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0003_work_requests'
down_revision = '0002_row_level_security'
branch_labels = None
depends_on = None


def _create_indexes(table_name: str, indexes: list[tuple[str, tuple[str, ...]]]) -> None:
    existing = {item['name'] for item in inspect(op.get_bind()).get_indexes(table_name)}
    for name, columns in indexes:
        if name not in existing:
            op.create_index(name, table_name, list(columns))


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if 'work_requests' not in tables:
        op.create_table(
            'work_requests',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('title', sa.String(length=180), nullable=False),
            sa.Column('description', sa.Text(), nullable=False, server_default=''),
            sa.Column('priority', sa.String(length=16), nullable=False, server_default='normal'),
            sa.Column('status', sa.String(length=24), nullable=False, server_default='new'),
            sa.Column('due_date', sa.Date(), nullable=True),
            sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id', ondelete='SET NULL'), nullable=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('assigned_to_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    _create_indexes('work_requests', [
        ('ix_work_requests_priority', ('priority',)),
        ('ix_work_requests_status', ('status',)),
        ('ix_work_requests_due_date', ('due_date',)),
        ('ix_work_requests_customer_id', ('customer_id',)),
        ('ix_work_requests_order_id', ('order_id',)),
        ('ix_work_requests_created_by_id', ('created_by_id',)),
        ('ix_work_requests_assigned_to_id', ('assigned_to_id',)),
        ('ix_work_requests_created_at', ('created_at',)),
        ('ix_work_requests_assignee_status_due', ('assigned_to_id', 'status', 'due_date')),
    ])

    tables = set(inspect(bind).get_table_names())
    if 'work_request_activity' not in tables:
        op.create_table(
            'work_request_activity',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('request_id', sa.Integer(), sa.ForeignKey('work_requests.id', ondelete='CASCADE'), nullable=False),
            sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('event_type', sa.String(length=24), nullable=False),
            sa.Column('from_status', sa.String(length=24), nullable=True),
            sa.Column('to_status', sa.String(length=24), nullable=True),
            sa.Column('note', sa.Text(), nullable=False, server_default=''),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    _create_indexes('work_request_activity', [
        ('ix_work_request_activity_request_id', ('request_id',)),
        ('ix_work_request_activity_actor_id', ('actor_id',)),
        ('ix_work_request_activity_created_at', ('created_at',)),
        ('ix_work_request_activity_request_created', ('request_id', 'created_at')),
    ])

    tables = set(inspect(bind).get_table_names())
    if 'notifications' not in tables:
        op.create_table(
            'notifications',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('request_id', sa.Integer(), sa.ForeignKey('work_requests.id', ondelete='SET NULL'), nullable=True),
            sa.Column('event_type', sa.String(length=24), nullable=False),
            sa.Column('message', sa.String(length=240), nullable=False),
            sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    _create_indexes('notifications', [
        ('ix_notifications_user_id', ('user_id',)),
        ('ix_notifications_request_id', ('request_id',)),
        ('ix_notifications_read_at', ('read_at',)),
        ('ix_notifications_created_at', ('created_at',)),
        ('ix_notifications_user_read_created', ('user_id', 'read_at', 'created_at')),
    ])

    if bind.dialect.name == 'postgresql':
        policies = [
            'ALTER TABLE work_requests ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE work_requests FORCE ROW LEVEL SECURITY',
            "CREATE POLICY work_requests_read_scope ON work_requests FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) ",
            "CREATE POLICY work_requests_insert_scope ON work_requests FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' AND created_by_id::text = COALESCE(current_setting('app.user_id', true), ''))",
            "CREATE POLICY work_requests_update_scope ON work_requests FOR UPDATE USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) ",
            'ALTER TABLE work_request_activity ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE work_request_activity FORCE ROW LEVEL SECURITY',
            "CREATE POLICY work_request_activity_read_scope ON work_request_activity FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id = request_id AND wr.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) ",
            "CREATE POLICY work_request_activity_insert_scope ON work_request_activity FOR INSERT WITH CHECK (actor_id::text = COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id = request_id AND wr.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')))))",
            'ALTER TABLE notifications ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE notifications FORCE ROW LEVEL SECURITY',
            "CREATE POLICY notifications_read_scope ON notifications FOR SELECT USING (user_id::text = COALESCE(current_setting('app.user_id', true), ''))",
            "CREATE POLICY notifications_insert_scope ON notifications FOR INSERT WITH CHECK (actor_id::text = COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id = request_id AND wr.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '') AND wr.created_by_id = user_id))))",
            "CREATE POLICY notifications_update_scope ON notifications FOR UPDATE USING (user_id::text = COALESCE(current_setting('app.user_id', true), '')) WITH CHECK (user_id::text = COALESCE(current_setting('app.user_id', true), ''))",
        ]
        for policy in policies:
            bind.execute(text(policy))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for name, table in [
            ('notifications_update_scope', 'notifications'),
            ('notifications_insert_scope', 'notifications'),
            ('notifications_read_scope', 'notifications'),
            ('work_request_activity_insert_scope', 'work_request_activity'),
            ('work_request_activity_read_scope', 'work_request_activity'),
            ('work_requests_update_scope', 'work_requests'),
            ('work_requests_insert_scope', 'work_requests'),
            ('work_requests_read_scope', 'work_requests'),
        ]:
            bind.execute(text(f'DROP POLICY IF EXISTS {name} ON {table}'))
    # Keep request and notification rows on downgrade to avoid deleting user data.
