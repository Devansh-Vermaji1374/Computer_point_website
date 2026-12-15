"""Initial Computer Point business schema."""
from alembic import op
from app.db import Base
from app import models

revision = '0001_initial'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # Keep this historical baseline limited to the tables that existed when
    # the migration was introduced. New schema belongs in a new revision.
    Base.metadata.create_all(bind=op.get_bind(), tables=[
        table for table in Base.metadata.sorted_tables
        if table.name not in {'work_requests', 'work_request_activity', 'notifications'}
    ])

def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
