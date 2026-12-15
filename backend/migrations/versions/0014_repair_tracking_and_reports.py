"""Add repair QR tracking links and worker completion reports."""
import secrets

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '0014_repair_tracking_and_reports'
down_revision = '0013_customer_messages'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column['name'] for column in sa.inspect(bind).get_columns('orders')}
    additions = (
        sa.Column('repair_tracking_token', sa.String(64), nullable=True),
        sa.Column('repair_diagnosis', sa.Text(), nullable=True),
        sa.Column('repair_parts_used', sa.Text(), nullable=True),
        sa.Column('repair_test_results', sa.Text(), nullable=True),
    )
    missing = [column for column in additions if column.name not in columns]
    if missing:
        with op.batch_alter_table('orders') as batch:
            for column in missing:
                batch.add_column(column)

    existing = {index['name'] for index in sa.inspect(bind).get_indexes('orders')}
    if 'uq_orders_repair_tracking_token' not in existing:
        op.create_index('uq_orders_repair_tracking_token', 'orders', ['repair_tracking_token'], unique=True)

    # Give existing repairs usable, distinct tracking links without changing
    # any customer, repair, payment, or history records.
    rows = bind.execute(text(
        "SELECT id FROM orders WHERE service_type = 'repair' AND repair_tracking_token IS NULL"
    )).fetchall()
    for row in rows:
        bind.execute(text('UPDATE orders SET repair_tracking_token = :token WHERE id = :id'),
                     {'token': secrets.token_urlsafe(32), 'id': row.id})

    if bind.dialect.name == 'postgresql':
        bind.execute(text(
            "CREATE POLICY orders_public_repair_tracking ON orders FOR SELECT USING ("
            "service_type = 'repair' AND repair_tracking_token = "
            "COALESCE(current_setting('app.public_tracking_token', true), ''))"
        ))
        bind.execute(text(
            "CREATE POLICY order_events_public_repair_tracking ON order_status_events FOR SELECT USING ("
            "customer_visible IS TRUE AND EXISTS (SELECT 1 FROM orders o WHERE o.id = order_status_events.order_id "
            "AND o.service_type = 'repair' AND o.repair_tracking_token = "
            "COALESCE(current_setting('app.public_tracking_token', true), '')))"
        ))
        bind.execute(text(
            "CREATE POLICY documents_public_repair_tracking ON documents FOR SELECT USING ("
            "bucket = 'repair-images' AND EXISTS (SELECT 1 FROM orders o WHERE o.id = documents.order_id "
            "AND o.service_type = 'repair' AND o.repair_tracking_token = "
            "COALESCE(current_setting('app.public_tracking_token', true), '')))"
        ))


def downgrade():
    # Keep generated public tracking tokens and completion reports on downgrade.
    # Removing these columns would discard user-entered business data.
    pass
