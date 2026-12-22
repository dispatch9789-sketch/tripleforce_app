"""add restroom quantity pricing inputs and review flag

Revision ID: 0007_cleaning_quantity_pricing
Revises: 0006_cleaning_starting_price
"""
from alembic import op
import sqlalchemy as sa


revision = "0007_cleaning_quantity_pricing"
down_revision = "0006_cleaning_starting_price"
branch_labels = None
depends_on = None


_COLUMNS = [
    ("restroom_quantity", sa.Integer(), "1"),
    ("restroom_size", sa.String(20), "'small'"),
    ("restroom_condition", sa.String(20), "'normal'"),
    ("requires_staff_review", sa.Boolean(), "false"),
]


def upgrade():
    bind = op.get_bind()
    if "restroom_cleaning_requests" not in sa.inspect(bind).get_table_names():
        return
    columns = {
        column["name"]
        for column in sa.inspect(bind).get_columns("restroom_cleaning_requests")
    }
    for name, column_type, default in _COLUMNS:
        if name not in columns:
            op.add_column(
                "restroom_cleaning_requests",
                sa.Column(
                    name,
                    column_type,
                    nullable=False,
                    server_default=sa.text(default),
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
    for name, _, _ in reversed(_COLUMNS):
        if name in columns:
            op.drop_column("restroom_cleaning_requests", name)
