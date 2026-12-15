"""Add business profile settings and repair parts usage ledger."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '0008_business_workflows'
down_revision = '0007_manager_role_policies'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if 'business_settings' not in tables:
        op.create_table(
            'business_settings',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('business_name', sa.String(160), nullable=False, server_default='Computer Point'),
            sa.Column('email', sa.String(255), nullable=True),
            sa.Column('phone', sa.String(32), nullable=True),
            sa.Column('address', sa.Text(), nullable=True),
            sa.Column('currency', sa.String(3), nullable=False, server_default='INR'),
            sa.Column('timezone', sa.String(80), nullable=False, server_default='Asia/Kolkata'),
            sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    if 'repair_part_usage' not in tables:
        op.create_table(
            'repair_part_usage',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('order_id', sa.Integer(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
            sa.Column('product_id', sa.Integer(), sa.ForeignKey('products.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.Column('unit_cost', sa.Numeric(14, 2), nullable=False),
            sa.Column('reference', sa.String(96), nullable=False),
            sa.Column('note', sa.Text(), nullable=False, server_default=''),
            sa.Column('used_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('order_id', 'reference', name='uq_repair_part_usage_order_reference'),
        )
        for name, column in (
            ('ix_repair_part_usage_order_id', 'order_id'),
            ('ix_repair_part_usage_product_id', 'product_id'),
            ('ix_repair_part_usage_used_by_id', 'used_by_id'),
            ('ix_repair_part_usage_created_at', 'created_at'),
        ):
            op.create_index(name, 'repair_part_usage', [column])

    if bind.dialect.name == 'sqlite':
        bind.execute(text("INSERT OR IGNORE INTO business_settings (id, business_name, currency, timezone) VALUES (1, 'Computer Point', 'INR', 'Asia/Kolkata')"))
    else:
        bind.execute(text("INSERT INTO business_settings (id, business_name, currency, timezone) VALUES (1, 'Computer Point', 'INR', 'Asia/Kolkata') ON CONFLICT (id) DO NOTHING"))
        for statement in (
            'ALTER TABLE business_settings ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE business_settings FORCE ROW LEVEL SECURITY',
            "CREATE POLICY business_settings_admin_scope ON business_settings FOR ALL USING (COALESCE(current_setting('app.user_role', true), '')='super_admin') WITH CHECK (COALESCE(current_setting('app.user_role', true), '')='super_admin')",
            'ALTER TABLE repair_part_usage ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE repair_part_usage FORCE ROW LEVEL SECURITY',
            "CREATE POLICY repair_part_usage_read_scope ON repair_part_usage FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR EXISTS (SELECT 1 FROM orders o WHERE o.id=order_id AND o.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), ''))) ",
            "CREATE POLICY repair_part_usage_insert_scope ON repair_part_usage FOR INSERT WITH CHECK (used_by_id::text=COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR EXISTS (SELECT 1 FROM orders o WHERE o.id=order_id AND o.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), ''))))",
        ):
            bind.execute(text(statement))


def downgrade():
    # Retain workflow records and business settings to avoid accidental data loss.
    pass
