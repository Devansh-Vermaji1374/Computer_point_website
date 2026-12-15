"""Enable PostgreSQL row-level policies for customer and finance data."""
from alembic import op
from sqlalchemy import text

revision='0002_row_level_security'
down_revision='0001_initial'
branch_labels=None
depends_on=None

POLICIES = [
    "ALTER TABLE customers ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE customers FORCE ROW LEVEL SECURITY",
    "CREATE POLICY customers_read_scope ON customers FOR SELECT USING (current_setting('app.user_role', true) IN ('super_admin','employee') OR (current_setting('app.user_role', true)='customer' AND id::text=current_setting('app.customer_id', true)))",
    "CREATE POLICY customers_write_scope ON customers FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','employee')) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee'))",
    "ALTER TABLE orders ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE orders FORCE ROW LEVEL SECURITY",
    "CREATE POLICY orders_scope ON orders FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','employee') OR (current_setting('app.user_role', true)='customer' AND customer_id::text=current_setting('app.customer_id', true))) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee') OR (current_setting('app.user_role', true)='customer' AND customer_id::text=current_setting('app.customer_id', true)))",
    "ALTER TABLE transactions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE transactions FORCE ROW LEVEL SECURITY",
    "CREATE POLICY transactions_read_scope ON transactions FOR SELECT USING (current_setting('app.user_role', true)='super_admin' OR (current_setting('app.user_role', true)='customer' AND customer_id::text=current_setting('app.customer_id', true)))",
    "CREATE POLICY transactions_write_scope ON transactions FOR INSERT WITH CHECK (current_setting('app.user_role', true)='super_admin')",
    "CREATE POLICY transactions_update_scope ON transactions FOR UPDATE USING (current_setting('app.user_role', true)='super_admin') WITH CHECK (current_setting('app.user_role', true)='super_admin')",
    "ALTER TABLE documents ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE documents FORCE ROW LEVEL SECURITY",
    "CREATE POLICY documents_read_scope ON documents FOR SELECT USING (current_setting('app.user_role', true) IN ('super_admin','employee') OR (current_setting('app.user_role', true)='customer' AND customer_id::text=current_setting('app.customer_id', true)))",
    "CREATE POLICY documents_write_scope ON documents FOR INSERT WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee') OR (current_setting('app.user_role', true)='customer' AND customer_id::text=current_setting('app.customer_id', true)))",
    "ALTER TABLE budgets ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE budgets FORCE ROW LEVEL SECURITY",
    "CREATE POLICY budgets_admin_scope ON budgets FOR ALL USING (current_setting('app.user_role', true)='super_admin') WITH CHECK (current_setting('app.user_role', true)='super_admin')",
    "ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY",
    "CREATE POLICY audit_admin_scope ON audit_logs FOR SELECT USING (current_setting('app.user_role', true)='super_admin')",
    "CREATE POLICY audit_insert_scope ON audit_logs FOR INSERT WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee','customer'))",
    "ALTER TABLE categories ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE categories FORCE ROW LEVEL SECURITY",
    "CREATE POLICY categories_finance_scope ON categories FOR ALL USING (current_setting('app.user_role', true)='super_admin') WITH CHECK (current_setting('app.user_role', true)='super_admin')",
    "ALTER TABLE suppliers ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE suppliers FORCE ROW LEVEL SECURITY",
    "CREATE POLICY suppliers_staff_scope ON suppliers FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','employee')) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee'))",
    "ALTER TABLE products ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE products FORCE ROW LEVEL SECURITY",
    "CREATE POLICY products_staff_scope ON products FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','employee')) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee'))",
    "ALTER TABLE inventory_movements ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE inventory_movements FORCE ROW LEVEL SECURITY",
    "CREATE POLICY inventory_movements_staff_scope ON inventory_movements FOR ALL USING (current_setting('app.user_role', true) IN ('super_admin','employee')) WITH CHECK (current_setting('app.user_role', true) IN ('super_admin','employee'))",
]

def upgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':
        for statement in POLICIES: bind.execute(text(statement))

def downgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':
        for table in ('customers','orders','transactions','documents','budgets','audit_logs','categories','suppliers','products','inventory_movements'):
            bind.execute(text(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY'))
