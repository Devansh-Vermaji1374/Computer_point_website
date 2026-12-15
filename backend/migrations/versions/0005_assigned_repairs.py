"""Assign repair orders to workers and scope the worker workspace."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0005_assigned_repairs'
down_revision = '0004_repair_timeline'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    order_columns = {column['name'] for column in inspector.get_columns('orders')}
    if 'assigned_to_id' not in order_columns:
        if bind.dialect.name == 'sqlite':
            with op.batch_alter_table('orders') as batch:
                batch.add_column(sa.Column('assigned_to_id', sa.Integer(), sa.ForeignKey('users.id', name='fk_orders_assigned_to_users', ondelete='SET NULL'), nullable=True))
        else:
            op.add_column('orders', sa.Column('assigned_to_id', sa.Integer(), sa.ForeignKey('users.id', name='fk_orders_assigned_to_users', ondelete='SET NULL'), nullable=True))
    if 'ix_orders_assigned_to_id' not in {item['name'] for item in inspect(bind).get_indexes('orders')}:
        op.create_index('ix_orders_assigned_to_id', 'orders', ['assigned_to_id'])

    notification_columns = {column['name'] for column in inspect(bind).get_columns('notifications')}
    if 'order_id' not in notification_columns:
        if bind.dialect.name == 'sqlite':
            with op.batch_alter_table('notifications') as batch:
                batch.add_column(sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', name='fk_notifications_order_id_orders', ondelete='SET NULL'), nullable=True))
        else:
            op.add_column('notifications', sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', name='fk_notifications_order_id_orders', ondelete='SET NULL'), nullable=True))
    if 'ix_notifications_order_id' not in {item['name'] for item in inspect(bind).get_indexes('notifications')}:
        op.create_index('ix_notifications_order_id', 'notifications', ['order_id'])

    if bind.dialect.name == 'postgresql':
        for statement in (
            'DROP POLICY IF EXISTS orders_scope ON orders',
            "CREATE POLICY orders_scope ON orders FOR ALL USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))) ",
            'DROP POLICY IF EXISTS order_status_events_read_scope ON order_status_events',
            'DROP POLICY IF EXISTS order_status_events_insert_scope ON order_status_events',
            "CREATE POLICY order_status_events_read_scope ON order_status_events FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND ((COALESCE(current_setting('app.user_role', true), '') = 'employee' AND o.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND o.customer_id::text = COALESCE(current_setting('app.customer_id', true), '')))))",
            "CREATE POLICY order_status_events_insert_scope ON order_status_events FOR INSERT WITH CHECK (actor_id::text = COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND o.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')))))",
            'DROP POLICY IF EXISTS notifications_insert_scope ON notifications',
            "CREATE POLICY notifications_insert_scope ON notifications FOR INSERT WITH CHECK (actor_id::text = COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND ((request_id IS NOT NULL AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id = request_id AND wr.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '') AND wr.created_by_id = user_id)) OR (order_id IS NOT NULL AND EXISTS (SELECT 1 FROM orders o JOIN users recipient ON recipient.id = user_id WHERE o.id = order_id AND o.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '') AND recipient.role = 'super_admin')))))",
        ):
            bind.execute(text(statement))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for statement in (
            'DROP POLICY IF EXISTS notifications_insert_scope ON notifications',
            "CREATE POLICY notifications_insert_scope ON notifications FOR INSERT WITH CHECK (actor_id::text = COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id = request_id AND wr.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '') AND wr.created_by_id = user_id))))",
            'DROP POLICY IF EXISTS order_status_events_read_scope ON order_status_events',
            "CREATE POLICY order_status_events_read_scope ON order_status_events FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND o.customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))))",
            'DROP POLICY IF EXISTS order_status_events_insert_scope ON order_status_events',
            "CREATE POLICY order_status_events_insert_scope ON order_status_events FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') AND actor_id::text = COALESCE(current_setting('app.user_id', true), ''))",
            'DROP POLICY IF EXISTS orders_scope ON orders',
            "CREATE POLICY orders_scope ON orders FOR ALL USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))) ",
        ):
            bind.execute(text(statement))
    # Retain assignments and notifications to avoid deleting existing data.
