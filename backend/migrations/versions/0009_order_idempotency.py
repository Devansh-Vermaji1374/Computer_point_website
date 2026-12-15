"""Add an idempotency key to orders so retries cannot create duplicate invoices."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0009_order_idempotency'
down_revision = '0008_business_workflows'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item['name'] for item in inspect(bind).get_columns('orders')}
    if 'idempotency_key' not in columns:
        op.add_column('orders', sa.Column('idempotency_key', sa.String(96), nullable=True))
    indexes = {item['name'] for item in inspect(bind).get_indexes('orders')}
    if 'ix_orders_idempotency_key' not in indexes:
        op.create_index('ix_orders_idempotency_key', 'orders', ['idempotency_key'], unique=True)


def downgrade():
    # Preserve keys used to protect order and invoice retries.
    pass
