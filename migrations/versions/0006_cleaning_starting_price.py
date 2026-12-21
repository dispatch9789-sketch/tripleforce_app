"""store restroom cleaning starting estimates and quote approvals

Revision ID: 0006_cleaning_starting_price
Revises: 0005_restroom_cleaning_requests
"""
from alembic import op
import sqlalchemy as sa


revision = "0006_cleaning_starting_price"
down_revision = "0005_restroom_cleaning_requests"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "restroom_cleaning_requests" not in sa.inspect(bind).get_table_names():
        return
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("restroom_cleaning_requests")
    }
    if "estimated_starting_price" not in columns:
        op.add_column(
            "restroom_cleaning_requests",
            sa.Column("estimated_starting_price", sa.Numeric(10, 2), nullable=True),
        )
    if "quote_approved" not in columns:
        op.add_column(
            "restroom_cleaning_requests",
            sa.Column(
                "quote_approved",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade():
    bind = op.get_bind()
    if "restroom_cleaning_requests" not in sa.inspect(bind).get_table_names():
        return
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("restroom_cleaning_requests")
    }
    if "quote_approved" in columns:
        op.drop_column("restroom_cleaning_requests", "quote_approved")
    if "estimated_starting_price" in columns:
        op.drop_column("restroom_cleaning_requests", "estimated_starting_price")
