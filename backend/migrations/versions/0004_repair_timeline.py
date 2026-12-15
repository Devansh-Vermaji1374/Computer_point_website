"""Record repair status changes for customer-visible timelines."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0004_repair_timeline'
down_revision = '0003_work_requests'
branch_labels = None
depends_on = None


def upgrade():
    if 'order_status_events' not in inspect(op.get_bind()).get_table_names():
        op.create_table(
            'order_status_events',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('from_status', sa.String(length=32), nullable=True),
            sa.Column('to_status', sa.String(length=32), nullable=False),
            sa.Column('note', sa.Text(), nullable=False, server_default=''),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    indexes = {index['name'] for index in inspect(op.get_bind()).get_indexes('order_status_events')}
    for name, columns in (
        ('ix_order_status_events_order_id', ('order_id',)),
        ('ix_order_status_events_actor_id', ('actor_id',)),
        ('ix_order_status_events_created_at', ('created_at',)),
        ('ix_order_status_events_order_created', ('order_id', 'created_at')),
    ):
        if name not in indexes:
            op.create_index(name, 'order_status_events', list(columns))

    if op.get_bind().dialect.name == 'postgresql':
        for statement in (
            'ALTER TABLE order_status_events ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE order_status_events FORCE ROW LEVEL SECURITY',
            "CREATE POLICY order_status_events_read_scope ON order_status_events FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') OR (COALESCE(current_setting('app.user_role', true), '') = 'customer' AND EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND o.customer_id::text = COALESCE(current_setting('app.customer_id', true), ''))))",
            "CREATE POLICY order_status_events_insert_scope ON order_status_events FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','employee') AND actor_id::text = COALESCE(current_setting('app.user_id', true), ''))",
        ):
            op.get_bind().execute(text(statement))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        bind.execute(text('DROP POLICY IF EXISTS order_status_events_insert_scope ON order_status_events'))
        bind.execute(text('DROP POLICY IF EXISTS order_status_events_read_scope ON order_status_events'))
    # Preserve repair history on downgrade; remove only the RLS policies.
