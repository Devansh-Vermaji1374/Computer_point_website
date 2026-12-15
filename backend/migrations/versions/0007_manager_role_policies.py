"""Separate manager operational access from admin and assigned worker access."""

from alembic import op
from sqlalchemy import text

revision = '0007_manager_role_policies'
down_revision = '0006_customer_repair_workflow'
branch_labels = None
depends_on = None


POLICIES = [
    ('customers_read_scope', 'customers', "FOR SELECT USING (current_setting('app.user_role', true) IN ('super_admin','manager') OR (current_setting('app.user_role', true)='customer' AND id::text=current_setting('app.customer_id', true)))"),
    ('customers_write_scope', 'customers', "FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','manager')) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','manager'))"),
    ('orders_read_scope', 'orders', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '')='customer' AND customer_id::text=COALESCE(current_setting('app.customer_id', true), '')))"),
    ('orders_insert_scope', 'orders', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"),
    ('orders_update_scope', 'orders', "FOR UPDATE USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))"),
    ('orders_delete_scope', 'orders', "FOR DELETE USING (COALESCE(current_setting('app.user_role', true), '')='super_admin')"),
    ('transactions_read_scope', 'transactions', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '')='super_admin' OR (COALESCE(current_setting('app.user_role', true), '')='customer' AND customer_id::text=COALESCE(current_setting('app.customer_id', true), '')))"),
    ('transactions_write_scope', 'transactions', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '')='super_admin')"),
    ('transactions_update_scope', 'transactions', "FOR UPDATE USING (COALESCE(current_setting('app.user_role', true), '')='super_admin') WITH CHECK (COALESCE(current_setting('app.user_role', true), '')='super_admin')"),
    ('budgets_admin_scope', 'budgets', "FOR ALL USING (COALESCE(current_setting('app.user_role', true), '')='super_admin') WITH CHECK (COALESCE(current_setting('app.user_role', true), '')='super_admin')"),
    ('categories_finance_scope', 'categories', "FOR ALL USING (COALESCE(current_setting('app.user_role', true), '')='super_admin') WITH CHECK (COALESCE(current_setting('app.user_role', true), '')='super_admin')"),
    ('audit_admin_scope', 'audit_logs', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '')='super_admin' OR (COALESCE(current_setting('app.user_role', true), '')='manager' AND entity_type IN ('customer','order','repair_order','work_request','product','supplier','document','user')))"),
    ('audit_insert_scope', 'audit_logs', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager','employee','customer'))"),
    ('suppliers_staff_scope', 'suppliers', "FOR ALL USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"),
    ('products_staff_scope', 'products', "FOR ALL USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"),
    ('inventory_movements_staff_scope', 'inventory_movements', "FOR ALL USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager')) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager'))"),
    ('documents_read_scope', 'documents', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='customer' AND customer_id::text=COALESCE(current_setting('app.customer_id', true), '')))"),
    ('documents_write_scope', 'documents', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='customer' AND customer_id::text=COALESCE(current_setting('app.customer_id', true), '')))"),
    ('work_requests_read_scope', 'work_requests', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))"),
    ('work_requests_insert_scope', 'work_requests', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') AND created_by_id::text=COALESCE(current_setting('app.user_id', true), ''))"),
    ('work_requests_update_scope', 'work_requests', "FOR UPDATE USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), ''))) WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))"),
    ('work_request_activity_read_scope', 'work_request_activity', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id=request_id AND wr.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))"),
    ('work_request_activity_insert_scope', 'work_request_activity', "FOR INSERT WITH CHECK (actor_id::text=COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id=request_id AND wr.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))))"),
    ('notifications_read_scope', 'notifications', "FOR SELECT USING (user_id::text=COALESCE(current_setting('app.user_id', true), ''))"),
    ('notifications_insert_scope', 'notifications', "FOR INSERT WITH CHECK (actor_id::text=COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND ((request_id IS NOT NULL AND EXISTS (SELECT 1 FROM work_requests wr WHERE wr.id=request_id AND wr.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '') AND wr.created_by_id=user_id)) OR (order_id IS NOT NULL AND EXISTS (SELECT 1 FROM orders o JOIN users recipient ON recipient.id=user_id WHERE o.id=order_id AND o.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '') AND recipient.role IN ('super_admin','manager'))))))"),
    ('notifications_update_scope', 'notifications', "FOR UPDATE USING (user_id::text=COALESCE(current_setting('app.user_id', true), '')) WITH CHECK (user_id::text=COALESCE(current_setting('app.user_id', true), ''))"),
    ('order_status_events_read_scope', 'order_status_events', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR EXISTS (SELECT 1 FROM orders o WHERE o.id=order_id AND ((COALESCE(current_setting('app.user_role', true), '')='employee' AND o.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')) OR (COALESCE(current_setting('app.user_role', true), '')='customer' AND o.customer_id::text=COALESCE(current_setting('app.customer_id', true), '') AND customer_visible=true))))"),
    ('order_status_events_insert_scope', 'order_status_events', "FOR INSERT WITH CHECK (actor_id::text=COALESCE(current_setting('app.user_id', true), '') AND (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND EXISTS (SELECT 1 FROM orders o WHERE o.id=order_id AND o.assigned_to_id::text=COALESCE(current_setting('app.user_id', true), '')))))"),
    ('repair_assignment_history_read_scope', 'repair_assignment_history', "FOR SELECT USING (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') OR (COALESCE(current_setting('app.user_role', true), '')='employee' AND worker_id::text=COALESCE(current_setting('app.user_id', true), '')))"),
    ('repair_assignment_history_insert_scope', 'repair_assignment_history', "FOR INSERT WITH CHECK (COALESCE(current_setting('app.user_role', true), '') IN ('super_admin','manager') AND assigned_by_id::text=COALESCE(current_setting('app.user_id', true), ''))"),
]


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != 'postgresql':
        return
    # Names changed during the repair workflow evolution; remove both old and
    # current policies before installing one scoped policy for each operation.
    old = [
        ('orders_scope', 'orders'), ('work_requests_read_scope', 'work_requests'),
        ('work_requests_insert_scope', 'work_requests'), ('work_requests_update_scope', 'work_requests'),
        ('work_request_activity_read_scope', 'work_request_activity'), ('work_request_activity_insert_scope', 'work_request_activity'),
        ('notifications_read_scope', 'notifications'), ('notifications_insert_scope', 'notifications'), ('notifications_update_scope', 'notifications'),
        ('order_status_events_read_scope', 'order_status_events'), ('order_status_events_insert_scope', 'order_status_events'),
        ('repair_assignment_history_read_scope', 'repair_assignment_history'), ('repair_assignment_history_insert_scope', 'repair_assignment_history'),
    ]
    old += [(name, table) for name, table, _ in POLICIES]
    for name, table in dict.fromkeys(old):
        bind.execute(text(f'DROP POLICY IF EXISTS {name} ON {table}'))
    for name, table, clause in POLICIES:
        bind.execute(text(f'CREATE POLICY {name} ON {table} {clause}'))


def downgrade():
    # Keep the more restrictive role separation rather than restoring policies
    # that gave workers access to the whole CRM and inventory.
    pass
