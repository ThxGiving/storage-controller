"""abnormal defrost cycles: end at the real defrost end (0.9.16)

Revision ID: 0014_abnormal_cycle_end
Revises: 0013_ha_incident_events
Create Date: 2026-12-05
"""

from alembic import op

revision = "0014_abnormal_cycle_end"
down_revision = "0013_ha_incident_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0.9.15 closed every lingering abnormal cycle (marked abnormal while its
    # defrost was still on, so it never got an end) at the moment of the first
    # evaluation after the upgrade — stretching cycles from months ago up to that
    # day, which the charts drew as one long defrost. Their real end is the first
    # persisted defrost "off" after their start (within 6 h — no defrost runs
    # longer, and raw samples of old periods may be pruned); without one it is
    # unknown and the cycle is given zero length.
    op.execute(
        """
        UPDATE defrost_cycles
        SET ended_at = COALESCE(
            (
                SELECT MIN(s.event_timestamp)
                FROM state_samples s
                WHERE s.storage_unit_id = defrost_cycles.storage_unit_id
                  AND s.role = 'defrost'
                  AND s.normalized_bool = 0
                  AND s.event_timestamp > defrost_cycles.started_at
                  AND s.event_timestamp <= datetime(defrost_cycles.started_at, '+6 hours')
            ),
            defrost_cycles.started_at
        )
        WHERE status = 'abnormal'
          AND recovery_started_at IS NULL
          AND ended_at IS NOT NULL
        """
    )


def downgrade() -> None:
    pass
