"""Add repair intake details, customer-visible updates, and assignment history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0006_customer_repair_workflow'
down_revision = '0005_assigned_repairs'
branch_labels = None
depends_on = None


def _add_missing_columns(table: str, columns: list[sa.Column]) -> None:
    bind = op.get_bind()
    existing = {column['name'] for column in inspect(bind).get_columns(table)}
    missing = [column for column in columns if column.name not in existing]
    if not missing:
        return
    if bind.dialect.name == 'sqlite':
        with op.batch_alter_table(table) as batch:
            for column in missing:
                batch.add_column(column)
    else:
        for column in missing:
            op.add_column(table, column)


def upgrade():
    bind = op.get_bind()
    _add_missing_columns('customers', [
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
    ])
    _add_missing_columns('orders', [
        sa.Column('device_name', sa.String(160), nullable=True),
        sa.Column('device_model', sa.String(160), nullable=True),
        sa.Column('serial_number', sa.String(120), nullable=True),
        sa.Column('reported_issue', sa.Text(), nullable=True),
        sa.Column('priority', sa.String(16), nullable=False, server_default='normal'),
        sa.Column('advance_payment_amount', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('advance_payment_method', sa.String(32), nullable=True),
        sa.Column('additional_instructions', sa.Text(), nullable=True),
    ])
    _add_missing_columns('order_status_events', [
        sa.Column('event_type', sa.String(24), nullable=False, server_default='status'),
        sa.Column('customer_visible', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('customer_message', sa.Text(), nullable=True),
    ])

    for name, table, column in (
        ('ix_customers_is_active', 'customers', 'is_active'),
        ('ix_orders_priority', 'orders', 'priority'),
        ('ix_order_status_events_event_type', 'order_status_events', 'event_type'),
        ('ix_order_status_events_customer_visible', 'order_status_events', 'customer_visible'),
    ):
        indexes = {index['name'] for index in inspect(bind).get_indexes(table)}
        if name not in indexes:
            op.create_index(name, table, [column])

    # Expose only generated customer_message text in the portal; never expose
    # legacy internal notes. This backfill is safe for both SQLite and Postgres.
    bind.execute(text("UPDATE order_status_events SET customer_visible = true WHERE event_type = 'status'"))

    tables = set(inspect(bind).get_table_names())
    if 'repair_assignment_history' not in tables:
        op.create_table(
            'repair_assignment_history',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('worker_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('assigned_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column('unassigned_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('note', sa.Text(), nullable=False, server_default=''),
        )
    indexes = {index['name'] for index in inspect(bind).get_indexes('repair_assignment_history')}
    for name, columns in (
        ('ix_repair_assignment_history_order_id', ('order_id',)),
        ('ix_repair_assignment_history_worker_id', ('worker_id',)),
        ('ix_repair_assignment_history_assigned_by_id', ('assigned_by_id',)),
        ('ix_repair_assignment_history_assigned_at', ('assigned_at',)),
        ('ix_repair_assignment_order_assigned', ('order_id', 'assigned_at')),
    ):
        if name not in indexes:
            op.create_index(name, 'repair_assignment_history', list(columns))

    # Existing status events remain visible as status milestones, but portal
    # responses will use safe generated text instead of their internal notes.
    if bind.dialect.name == 'postgresql':
        for statement in (
            'DROP POLICY IF EXISTS orders_scope ON orders',
            "CREATE POLICY orders_read_scope ON orders FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))) ",
            "CREATE POLICY orders_insert_scope ON orders FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin')",
            "CREATE POLICY orders_update_scope ON orders FOR UPDATE USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND assigned_to_id::text = COALESCE(current_setting('app.user_id', true), ''))) ",
            "CREATE POLICY orders_delete_scope ON orders FOR DELETE USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin')",
            'DROP POLICY IF EXISTS order_status_events_read_scope ON order_status_events',
            "CREATE POLICY order_status_events_read_scope ON order_status_events FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND ((COALESCE(current_setting('app.user_role', true), '') = 'employee' AND o.assigned_to_id::text = COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND o.customer_id::text = COALESCE(current_setting('app.customer_id', true), '') AND customer_visible = true))))",
            'ALTER TABLE repair_assignment_history ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE repair_assignment_history FORCE ROW LEVEL SECURITY',
            "CREATE POLICY repair_assignment_history_read_scope ON repair_assignment_history FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' OR (COALESCE(current_setting('app.user_role', true), '') = 'employee' AND worker_id::text = COALESCE(current_setting('app.user_id', true), ''))) ",
            "CREATE POLICY repair_assignment_history_insert_scope ON repair_assignment_history FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') = 'super_admin' AND assigned_by_id::text = COALESCE(current_setting('app.user_id', true), ''))",
        ):
            bind.execute(text(statement))

    # Preserve historical assignments where the existing assignee is known.
    if 'ix_orders_assigned_to_id' in {item['name'] for item in inspect(bind).get_indexes('orders')}:
        bind.execute(text("INSERT INTO repair_assignment_history (order_id, worker_id, assigned_by_id, assigned_at, note) SELECT o.id, o.assigned_to_id, NULL, o.created_at, 'Assignment history imported from current repair assignment.' FROM orders o WHERE o.service_type = 'repair' AND o.assigned_to_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM repair_assignment_history h WHERE h.order_id = o.id)"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        bind.execute(text('DROP POLICY IF EXISTS repair_assignment_history_insert_scope ON repair_assignment_history'))
        bind.execute(text('DROP POLICY IF EXISTS repair_assignment_history_read_scope ON repair_assignment_history'))
        bind.execute(text('ALTER TABLE repair_assignment_history DISABLE ROW LEVEL SECURITY'))
    # Keep added fields and assignment history so a downgrade cannot erase
    # customer, repair, or workflow data.
