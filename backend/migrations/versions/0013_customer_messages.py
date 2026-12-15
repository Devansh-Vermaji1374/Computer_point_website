"""Persist private customer-to-business conversations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '0013_customer_messages'
down_revision = '0012_service_workflows'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if 'customer_messages' not in sa.inspect(bind).get_table_names():
        op.create_table(
            'customer_messages',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id', ondelete='CASCADE'), nullable=False),
            sa.Column('sender_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('message', sa.Text(), nullable=False),
            sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        )
    existing = {index['name'] for index in sa.inspect(bind).get_indexes('customer_messages')}
    for name, columns in (
        ('ix_customer_messages_customer_id', ['customer_id']),
        ('ix_customer_messages_sender_user_id', ['sender_user_id']),
        ('ix_customer_messages_read_at', ['read_at']),
        ('ix_customer_messages_created_at', ['created_at']),
        ('ix_customer_messages_customer_created', ['customer_id', 'created_at']),
    ):
        if name not in existing:
            op.create_index(name, 'customer_messages', columns)

    if bind.dialect.name == 'postgresql':
        bind.execute(text('ALTER TABLE customer_messages ENABLE ROW LEVEL SECURITY'))
        bind.execute(text('ALTER TABLE customer_messages FORCE ROW LEVEL SECURITY'))
        bind.execute(text(
            "CREATE POLICY customer_messages_select ON customer_messages FOR SELECT USING ("
            "COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "(COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id = "
            "NULLIF(current_setting('app.customer_id', true), '')::integer))"
        ))
        bind.execute(text(
            "CREATE POLICY customer_messages_insert ON customer_messages FOR INSERT WITH CHECK ("
            "sender_user_id = NULLIF(current_setting('app.user_id', true), '')::integer AND ("
            "COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "(COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id = "
            "NULLIF(current_setting('app.customer_id', true), '')::integer)))"
        ))
        bind.execute(text(
            "CREATE POLICY customer_messages_read_update ON customer_messages FOR UPDATE USING ("
            "sender_user_id <> NULLIF(current_setting('app.user_id', true), '')::integer AND ("
            "COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "(COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id = "
            "NULLIF(current_setting('app.customer_id', true), '')::integer))) WITH CHECK ("
            "sender_user_id <> NULLIF(current_setting('app.user_id', true), '')::integer AND ("
            "COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "(COALESCE(current_setting('app.user_role', true), '') = 'customer' AND customer_id = "
            "NULLIF(current_setting('app.customer_id', true), '')::integer)))"
        ))


def downgrade():
    # Preserve messages on downgrade to avoid discarding customer communication history.
    pass
