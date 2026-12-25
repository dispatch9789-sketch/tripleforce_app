"""add event-services bookings, payments, and expenses

Revision ID: 0008_event_services
Revises: 0007_cleaning_quantity_pricing
"""
from alembic import op
import sqlalchemy as sa


revision = "0008_event_services"
down_revision = "0007_cleaning_quantity_pricing"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "event_service_requests" not in tables:
        op.create_table(
            "event_service_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("business_name", sa.String(255), nullable=False),
            sa.Column("contact_name", sa.String(200), nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("phone", sa.String(50), nullable=False),
            sa.Column("pickup_address", sa.String(500), nullable=False),
            sa.Column("venue_address", sa.String(500), nullable=False),
            sa.Column("event_datetime", sa.DateTime(), nullable=False),
            sa.Column("return_visit", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("setup_hours", sa.Numeric(6, 2), nullable=False, server_default="0"),
            sa.Column("breakdown_hours", sa.Numeric(6, 2), nullable=False, server_default="0"),
            sa.Column("event_delivery", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("setup_assistance", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("breakdown_assistance", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("equipment_pickup", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("instructions", sa.Text()),
            sa.Column("mileage", sa.Numeric(8, 2)),
            sa.Column("mileage_status", sa.String(20), nullable=False, server_default="not_required"),
            sa.Column("estimated_price", sa.Numeric(10, 2), nullable=False),
            sa.Column("requires_manual_review", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("quote_amount", sa.Numeric(10, 2)),
            sa.Column("quote_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("quote_notes", sa.Text()),
            sa.Column("scheduled_start", sa.DateTime()),
            sa.Column("scheduled_end", sa.DateTime()),
            sa.Column("status", sa.String(30), nullable=False, server_default="new"),
            sa.Column("staff_notes", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_event_service_requests_status",
            "event_service_requests",
            ["status"],
        )

    tables = set(sa.inspect(bind).get_table_names())
    if "event_service_payments" not in tables:
        op.create_table(
            "event_service_payments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "event_request_id", sa.Integer(),
                sa.ForeignKey("event_service_requests.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("amount", sa.Numeric(10, 2), nullable=False),
            sa.Column("payment_date", sa.Date(), nullable=False),
            sa.Column("payment_method", sa.String(50)),
            sa.Column("reference_number", sa.String(200)),
            sa.Column("notes", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_event_service_payments_event_request_id",
            "event_service_payments",
            ["event_request_id"],
        )

    tables = set(sa.inspect(bind).get_table_names())
    if "event_service_expenses" not in tables:
        op.create_table(
            "event_service_expenses",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "event_request_id", sa.Integer(),
                sa.ForeignKey("event_service_requests.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("expense_date", sa.Date(), nullable=False),
            sa.Column("category", sa.String(100), nullable=False, server_default="Other"),
            sa.Column("description", sa.String(500)),
            sa.Column("amount", sa.Numeric(10, 2), nullable=False),
            sa.Column("vendor", sa.String(200)),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_event_service_expenses_event_request_id",
            "event_service_expenses",
            ["event_request_id"],
        )


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "event_service_expenses" in tables:
        op.drop_index(
            "ix_event_service_expenses_event_request_id",
            table_name="event_service_expenses",
        )
        op.drop_table("event_service_expenses")
    if "event_service_payments" in tables:
        op.drop_index(
            "ix_event_service_payments_event_request_id",
            table_name="event_service_payments",
        )
        op.drop_table("event_service_payments")
    if "event_service_requests" in tables:
        op.drop_index(
            "ix_event_service_requests_status",
            table_name="event_service_requests",
        )
        op.drop_table("event_service_requests")
