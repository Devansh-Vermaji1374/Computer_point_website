"""Add supplier purchase orders, receipts, invoices, and payments."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0010_supplier_purchasing'
down_revision = '0009_order_idempotency'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    supplier_columns = {column['name'] for column in inspect(bind).get_columns('suppliers')}
    if 'is_active' not in supplier_columns:
        if bind.dialect.name == 'sqlite':
            with op.batch_alter_table('suppliers') as batch:
                batch.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
        else:
            op.add_column('suppliers', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
    if 'ix_suppliers_is_active' not in {item['name'] for item in inspect(bind).get_indexes('suppliers')}:
        op.create_index('ix_suppliers_is_active', 'suppliers', ['is_active'])

    definitions = [
        ('supplier_purchase_orders', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_number', sa.String(32), nullable=False),
            sa.Column('idempotency_key', sa.String(96), nullable=True),
            sa.Column('supplier_id', sa.Integer(), sa.ForeignKey('suppliers.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('status', sa.String(24), nullable=False, server_default='ordered'),
            sa.Column('subtotal', sa.Numeric(14, 2), nullable=False),
            sa.Column('tax_rate', sa.Numeric(5, 2), nullable=False, server_default='0'),
            sa.Column('tax_amount', sa.Numeric(14, 2), nullable=False, server_default='0'),
            sa.Column('total_amount', sa.Numeric(14, 2), nullable=False),
            sa.Column('notes', sa.Text(), nullable=False, server_default=''),
            sa.Column('expected_on', sa.Date(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        ]),
        ('supplier_purchase_order_items', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('purchase_order_id', sa.Integer(), sa.ForeignKey('supplier_purchase_orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('product_id', sa.Integer(), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('quantity_ordered', sa.Integer(), nullable=False),
            sa.Column('quantity_received', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('unit_cost', sa.Numeric(14, 2), nullable=False),
            sa.UniqueConstraint('purchase_order_id', 'product_id', name='uq_purchase_order_product'),
        ]),
        ('supplier_receipts', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('purchase_order_id', sa.Integer(), sa.ForeignKey('supplier_purchase_orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('reference', sa.String(96), nullable=False),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('purchase_order_id', 'reference', name='uq_supplier_receipt_reference'),
        ]),
        ('supplier_receipt_items', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('receipt_id', sa.Integer(), sa.ForeignKey('supplier_receipts.id', ondelete='CASCADE'), nullable=False),
            sa.Column('purchase_order_item_id', sa.Integer(), sa.ForeignKey('supplier_purchase_order_items.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('quantity_received', sa.Integer(), nullable=False),
            sa.UniqueConstraint('receipt_id', 'purchase_order_item_id', name='uq_supplier_receipt_po_item'),
        ]),
        ('supplier_invoices', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('purchase_order_id', sa.Integer(), sa.ForeignKey('supplier_purchase_orders.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('supplier_id', sa.Integer(), sa.ForeignKey('suppliers.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('invoice_number', sa.String(96), nullable=False),
            sa.Column('amount', sa.Numeric(14, 2), nullable=False),
            sa.Column('amount_paid', sa.Numeric(14, 2), nullable=False, server_default='0'),
            sa.Column('due_on', sa.Date(), nullable=True),
            sa.Column('status', sa.String(16), nullable=False, server_default='unpaid'),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('supplier_id', 'invoice_number', name='uq_supplier_invoice_number'),
        ]),
        ('supplier_payments', [
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('invoice_id', sa.Integer(), sa.ForeignKey('supplier_invoices.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('amount', sa.Numeric(14, 2), nullable=False),
            sa.Column('payment_method', sa.String(32), nullable=False),
            sa.Column('idempotency_key', sa.String(96), nullable=False),
            sa.Column('transaction_id', sa.Integer(), sa.ForeignKey('transactions.id', ondelete='SET NULL'), nullable=True, unique=True),
            sa.Column('paid_on', sa.Date(), nullable=False, server_default=sa.func.current_date()),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('idempotency_key', name='uq_supplier_payment_idempotency'),
        ]),
    ]
    for name, columns in definitions:
        if name not in tables:
            op.create_table(name, *columns)

    for name, table, column in (
        ('ix_supplier_purchase_orders_order_number', 'supplier_purchase_orders', 'order_number'),
        ('ix_supplier_purchase_orders_idempotency_key', 'supplier_purchase_orders', 'idempotency_key'),
        ('ix_supplier_purchase_orders_supplier_id', 'supplier_purchase_orders', 'supplier_id'),
        ('ix_supplier_purchase_orders_status', 'supplier_purchase_orders', 'status'),
        ('ix_supplier_purchase_orders_created_by_id', 'supplier_purchase_orders', 'created_by_id'),
        ('ix_supplier_purchase_orders_created_at', 'supplier_purchase_orders', 'created_at'),
        ('ix_supplier_purchase_order_items_purchase_order_id', 'supplier_purchase_order_items', 'purchase_order_id'),
        ('ix_supplier_purchase_order_items_product_id', 'supplier_purchase_order_items', 'product_id'),
        ('ix_supplier_receipts_purchase_order_id', 'supplier_receipts', 'purchase_order_id'),
        ('ix_supplier_receipts_created_by_id', 'supplier_receipts', 'created_by_id'),
        ('ix_supplier_receipts_created_at', 'supplier_receipts', 'created_at'),
        ('ix_supplier_receipt_items_receipt_id', 'supplier_receipt_items', 'receipt_id'),
        ('ix_supplier_receipt_items_purchase_order_item_id', 'supplier_receipt_items', 'purchase_order_item_id'),
        ('ix_supplier_invoices_purchase_order_id', 'supplier_invoices', 'purchase_order_id'),
        ('ix_supplier_invoices_supplier_id', 'supplier_invoices', 'supplier_id'),
        ('ix_supplier_invoices_status', 'supplier_invoices', 'status'),
        ('ix_supplier_invoices_created_by_id', 'supplier_invoices', 'created_by_id'),
        ('ix_supplier_invoices_created_at', 'supplier_invoices', 'created_at'),
        ('ix_supplier_payments_invoice_id', 'supplier_payments', 'invoice_id'),
        ('ix_supplier_payments_paid_on', 'supplier_payments', 'paid_on'),
        ('ix_supplier_payments_created_by_id', 'supplier_payments', 'created_by_id'),
    ):
        indexes = {item['name'] for item in inspect(bind).get_indexes(table)}
        if name not in indexes:
            op.create_index(name, table, [column], unique=name in {
                'ix_supplier_purchase_orders_order_number', 'ix_supplier_purchase_orders_idempotency_key'
            })
    if 'ix_supplier_purchase_supplier_status' not in {
        item['name'] for item in inspect(bind).get_indexes('supplier_purchase_orders')
    }:
        op.create_index('ix_supplier_purchase_supplier_status', 'supplier_purchase_orders',
                        ['supplier_id', 'status', 'created_at'])

    if bind.dialect.name == 'postgresql':
        for table in ('supplier_purchase_orders', 'supplier_purchase_order_items', 'supplier_receipts',
                      'supplier_receipt_items', 'supplier_invoices', 'supplier_payments'):
            bind.execute(text(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY'))
            bind.execute(text(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY'))
            bind.execute(text(
                f"CREATE POLICY {table}_manager_scope ON {table} FOR ALL "
                "USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) "
                "WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"
            ))


def downgrade():
    # Purchasing and payment records are retained to avoid destructive rollback.
    pass
