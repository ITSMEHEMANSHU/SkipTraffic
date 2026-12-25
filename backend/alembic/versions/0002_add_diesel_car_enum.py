"""Add diesel_car category and diesel powertrain enum values.

Revision ID: 0002_add_diesel_car_enum
Revises: 0001_initial_schema
Create Date: 2026-12-26
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0002_add_diesel_car_enum"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE vehicle_category_enum ADD VALUE IF NOT EXISTS 'diesel_car'")
    op.execute("ALTER TYPE powertrain_enum ADD VALUE IF NOT EXISTS 'diesel'")


def downgrade() -> None:
    # PostgreSQL does not support removing individual values from an ENUM cleanly.
    pass
