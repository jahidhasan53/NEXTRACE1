"""update_testing_sessions_lifecycle_and_expiration

Revision ID: 2340b055210d
Revises: 5a59cb22776f
Create Date: 2026-12-10 10:51:13.296464
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '2340b055210d'
down_revision: Union[str, None] = '5a59cb22776f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('testing_sessions', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_testing_sessions_valid_status'), type_='check')
        batch_op.drop_constraint(op.f('ck_testing_sessions_ended_after_started'), type_='check')
        batch_op.add_column(
            sa.Column('duration_minutes', sa.Integer(), nullable=False, server_default='60')
        )
        batch_op.add_column(
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.alter_column(
            'started_at',
            existing_type=sa.DateTime(timezone=True),
            nullable=True,
        )
        batch_op.create_index(
            batch_op.f('ix_testing_sessions_expires_at'), ['expires_at'], unique=False
        )

    op.execute(
        """
        UPDATE testing_sessions
        SET status = CASE
            WHEN status = 'pending' THEN 'CREATED'
            WHEN status = 'active' THEN 'ACTIVE'
            WHEN status = 'completed' THEN 'COMPLETED'
            WHEN status IN ('paused', 'terminated') THEN 'CANCELLED'
            ELSE status
        END
        """
    )

    with op.batch_alter_table('testing_sessions', schema=None) as batch_op:
        batch_op.create_check_constraint(
            op.f('ck_testing_sessions_valid_status'),
            "status IN ('CREATED', 'ACTIVE', 'COMPLETED', 'CANCELLED', 'EXPIRED')",
        )
        batch_op.create_check_constraint(
            op.f('ck_testing_sessions_ended_after_started'),
            "ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)",
        )
        batch_op.create_check_constraint(
            op.f('ck_testing_sessions_positive_duration_minutes'),
            "duration_minutes >= 1",
        )


def downgrade() -> None:
    with op.batch_alter_table('testing_sessions', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_testing_sessions_positive_duration_minutes'), type_='check')
        batch_op.drop_constraint(op.f('ck_testing_sessions_ended_after_started'), type_='check')
        batch_op.drop_constraint(op.f('ck_testing_sessions_valid_status'), type_='check')

    op.execute(
        """
        UPDATE testing_sessions
        SET status = CASE
            WHEN status = 'CREATED' THEN 'pending'
            WHEN status = 'ACTIVE' THEN 'active'
            WHEN status = 'COMPLETED' THEN 'completed'
            WHEN status IN ('CANCELLED', 'EXPIRED') THEN 'terminated'
            ELSE status
        END,
        started_at = COALESCE(started_at, created_at)
        """
    )

    with op.batch_alter_table('testing_sessions', schema=None) as batch_op:
        batch_op.create_check_constraint(
            op.f('ck_testing_sessions_valid_status'),
            "status IN ('pending', 'active', 'paused', 'completed', 'terminated')",
        )
        batch_op.create_check_constraint(
            op.f('ck_testing_sessions_ended_after_started'),
            "ended_at IS NULL OR ended_at >= started_at",
        )
        batch_op.drop_index(batch_op.f('ix_testing_sessions_expires_at'))
        batch_op.alter_column(
            'started_at',
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )
        batch_op.drop_column('expires_at')
        batch_op.drop_column('duration_minutes')
