"""update_permission_events_for_consent_workflow

Revision ID: 718f068044c3
Revises: 2340b055210d
Create Date: 2026-12-10 10:59:51.759554
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '718f068044c3'
down_revision: Union[str, None] = '2340b055210d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('permission_events', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_permission_events_valid_permission_type'), type_='check')
        batch_op.drop_constraint(op.f('ck_permission_events_valid_action'), type_='check')
        batch_op.drop_constraint(op.f('ck_permission_events_valid_permission_status'), type_='check')
        batch_op.add_column(
            sa.Column(
                'consent_given',
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch_op.add_column(
            sa.Column('client_event_id', sa.String(length=64), nullable=True)
        )
        batch_op.create_unique_constraint(
            'uq_permission_events_session_client_event',
            ['session_id', 'client_event_id'],
        )
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_permission_type'),
            "permission_type IN ('CAMERA', 'GPS', 'camera', 'location')",
        )
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_action'),
            "action IN ("
            "'REQUESTED', 'GRANTED', 'DENIED', 'DISMISSED', 'UNAVAILABLE', "
            "'TIMEOUT', 'REVOKED', 'STOPPED', 'CLEARED', 'ERROR', "
            "'requested', 'granted', 'denied', 'revoked', 'stopped', 'cleared'"
            ")",
        )
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_permission_status'),
            "permission_status IN ("
            "'PROMPT', 'GRANTED', 'DENIED', 'DISMISSED', 'UNAVAILABLE', "
            "'TIMEOUT', 'REVOKED', 'STOPPED', 'CLEARED', 'ERROR', "
            "'prompt', 'granted', 'denied', 'stopped', 'cleared', 'error'"
            ")",
        )


def downgrade() -> None:
    with op.batch_alter_table('permission_events', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_permission_events_valid_permission_status'), type_='check')
        batch_op.drop_constraint(op.f('ck_permission_events_valid_action'), type_='check')
        batch_op.drop_constraint(op.f('ck_permission_events_valid_permission_type'), type_='check')
        batch_op.drop_constraint(
            'uq_permission_events_session_client_event', type_='unique'
        )
        batch_op.drop_column('client_event_id')
        batch_op.drop_column('consent_given')
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_permission_type'),
            "permission_type IN ('camera', 'location')",
        )
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_action'),
            "action IN ('requested', 'granted', 'denied', 'revoked', 'stopped', 'cleared')",
        )
        batch_op.create_check_constraint(
            op.f('ck_permission_events_valid_permission_status'),
            "permission_status IN ('prompt', 'granted', 'denied', 'stopped', 'cleared', 'error')",
        )
