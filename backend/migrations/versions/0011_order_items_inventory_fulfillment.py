"""Add order lines and inventory fulfillment/return history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0011_order_items_inventory_fulfillment'
down_revision = '0010_supplier_purchasing'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    definitions = [
        ('order_items', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('product_id', sa.Integer(), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.Column('unit_price', sa.Numeric(14, 2), nullable=False),
            sa.Column('discount_amount', sa.Numeric(14, 2), nullable=False, server_default='0'),
            sa.Column('tax_rate', sa.Numeric(5, 2), nullable=False, server_default='0'),
            sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0'),
            sa.Column('line_total', sa.Numeric(14, 2), nullable=False),
            sa.UniqueConstraint('order_id', 'product_id', name='uq_order_product'),
        ]),
        ('order_stock_returns', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('reference', sa.String(96), nullable=False),
            sa.Column('reason', sa.Text(), nullable=False),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('order_id', 'reference', name='uq_order_return_reference'),
        ]),
        ('order_stock_return_items', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('return_id', sa.Integer(), sa.ForeignKey('order_stock_returns.id', ondelete='CASCADE'), nullable=False),
            sa.Column('order_item_id', sa.Integer(), sa.ForeignKey('order_items.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.UniqueConstraint('return_id', 'order_item_id', name='uq_order_return_item'),
        ]),
    ]
    for name, columns in definitions:
        if name not in tables:
            op.create_table(name, *columns)
    for name, table, column in (
        ('ix_order_items_order_id', 'order_items', 'order_id'),
        ('ix_order_items_product_id', 'order_items', 'product_id'),
        ('ix_order_stock_returns_order_id', 'order_stock_returns', 'order_id'),
        ('ix_order_stock_returns_created_by_id', 'order_stock_returns', 'created_by_id'),
        ('ix_order_stock_returns_created_at', 'order_stock_returns', 'created_at'),
        ('ix_order_stock_return_items_return_id', 'order_stock_return_items', 'return_id'),
        ('ix_order_stock_return_items_order_item_id', 'order_stock_return_items', 'order_item_id'),
    ):
        indexes = {item['name'] for item in inspect(bind).get_indexes(table)}
        if name not in indexes:
            op.create_index(name, table, [column])
    if bind.dialect.name == 'postgresql':
        bind.execute(text('ALTER TABLE order_items ENABLE ROW LEVEL SECURITY'))
        bind.execute(text('ALTER TABLE order_items FORCE ROW LEVEL SECURITY'))
        bind.execute(text(
            "CREATE POLICY order_items_read_scope ON order_items FOR SELECT USING "
            "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "EXISTS (SELECT 1 FROM orders o WHERE o.id=order_id AND o.assigned_to_id::text="
            "COALESCE(current_setting('app.user_id', true), '')))"
        ))
        bind.execute(text(
            "CREATE POLICY order_items_write_scope ON order_items FOR ALL USING "
            "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) "
            "WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"
        ))
        for table in ('order_stock_returns', 'order_stock_return_items'):
            bind.execute(text(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY'))
            bind.execute(text(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY'))
            bind.execute(text(
                f"CREATE POLICY {table}_manager_scope ON {table} FOR ALL USING "
                "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) "
                "WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"
            ))


def downgrade():
    # Retain order and inventory movement history to avoid destructive rollback.
    pass
