"""Structured printing and form-filling service workflows."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '0012_service_workflows'
down_revision = '0011_order_items_inventory_fulfillment'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if 'approved_by_id' not in {column['name'] for column in inspector.get_columns('supplier_purchase_orders')}:
        with op.batch_alter_table('supplier_purchase_orders') as batch:
            batch.add_column(sa.Column(
                'approved_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL', name='fk_supplier_po_approved_by'), nullable=True))
    if 'approved_at' not in {column['name'] for column in sa.inspect(bind).get_columns('supplier_purchase_orders')}:
        with op.batch_alter_table('supplier_purchase_orders') as batch:
            batch.add_column(sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    if 'service_pricing_rules' not in inspector.get_table_names():
        op.create_table(
            'service_pricing_rules',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('service_type', sa.String(24), nullable=False),
            sa.Column('name', sa.String(120), nullable=False),
            sa.Column('unit_label', sa.String(32), nullable=False),
            sa.Column('unit_price', sa.Numeric(14, 2), nullable=False),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint('service_type', 'name', name='uq_service_pricing_rule_name'),
        )
    if 'service_order_details' not in inspector.get_table_names():
        op.create_table(
            'service_order_details',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False, unique=True),
            sa.Column('pricing_rule_id', sa.Integer(), sa.ForeignKey('service_pricing_rules.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('billable_units', sa.Integer(), nullable=False),
            sa.Column('unit_price', sa.Numeric(14, 2), nullable=False),
            sa.Column('details_json', sa.Text(), nullable=False),
            sa.Column('completion_note', sa.Text(), nullable=True),
        )
    for name, table, column in (
        ('ix_service_pricing_rules_service_type', 'service_pricing_rules', 'service_type'),
        ('ix_service_pricing_rules_is_active', 'service_pricing_rules', 'is_active'),
        ('ix_service_order_details_order_id', 'service_order_details', 'order_id'),
        ('ix_service_order_details_pricing_rule_id', 'service_order_details', 'pricing_rule_id'),
    ):
        if name not in {index['name'] for index in sa.inspect(bind).get_indexes(table)}:
            op.create_index(name, table, [column], unique=(table == 'service_order_details' and column == 'order_id'))
    if bind.dialect.name == 'postgresql':
        for table in ('service_pricing_rules', 'service_order_details'):
            bind.execute(text(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY'))
            bind.execute(text(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY'))
        bind.execute(text(
            "CREATE POLICY service_pricing_select ON service_pricing_rules FOR SELECT USING "
            "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager','employee'))"
        ))
        bind.execute(text(
            "CREATE POLICY service_pricing_write ON service_pricing_rules FOR ALL USING "
            "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) "
            "WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"
        ))
        bind.execute(text(
            "CREATE POLICY service_order_details_access ON service_order_details FOR ALL USING "
            "(COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND "
            "((COALESCE(current_setting('app.user_role', true), '') = 'employee' AND o.assigned_to_id = "
            "NULLIF(current_setting('app.user_id', true), '')::integer) OR "
            "(COALESCE(current_setting('app.user_role', true), '') = 'customer' AND o.customer_id = "
            "NULLIF(current_setting('app.customer_id', true), '')::integer)))) "
            "WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR "
            "EXISTS (SELECT 1 FROM orders o WHERE o.id = order_id AND "
            "COALESCE(current_setting('app.user_role', true), '') = 'employee' AND o.assigned_to_id = "
            "NULLIF(current_setting('app.user_id', true), '')::integer))"
        ))


def downgrade():
    # Keep service and price history on rollback; dropping these tables would lose business records.
    pass
