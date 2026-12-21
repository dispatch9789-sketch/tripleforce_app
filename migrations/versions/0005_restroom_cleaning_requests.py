"""add restroom cleaning service requests

Revision ID: 0005_restroom_cleaning_requests
Revises: 0004_customer_portal
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_restroom_cleaning_requests"
down_revision = "0004_customer_portal"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "restroom_cleaning_requests" in sa.inspect(bind).get_table_names():
        return

    op.create_table(
        "restroom_cleaning_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_name", sa.String(255), nullable=False),
        sa.Column("contact_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(50), nullable=False),
        sa.Column("service_address", sa.String(500), nullable=False),
        sa.Column("cleaning_type", sa.String(50), nullable=False),
        sa.Column("frequency", sa.String(50), nullable=False),
        sa.Column("preferred_date", sa.Date(), nullable=False),
        sa.Column("site_details", sa.Text()),
        sa.Column("quote_amount", sa.Numeric(10, 2)),
        sa.Column("quote_notes", sa.Text()),
        sa.Column("scheduled_date", sa.Date()),
        sa.Column("status", sa.String(30), nullable=False, server_default="new"),
        sa.Column("staff_notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_restroom_cleaning_requests_status",
        "restroom_cleaning_requests",
        ["status"],
    )


def downgrade():
    bind = op.get_bind()
    if "restroom_cleaning_requests" not in sa.inspect(bind).get_table_names():
        return
    op.drop_index("ix_restroom_cleaning_requests_status", table_name="restroom_cleaning_requests")
    op.drop_table("restroom_cleaning_requests")
