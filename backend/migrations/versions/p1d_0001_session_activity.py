"""Track session activity and retain null content for structured tool calls."""
from alembic import op
import sqlalchemy as sa

revision = "p1d_0001"
down_revision = "p1a_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("last_active_at", sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE sessions s SET last_active_at = greatest(s.created_at, (
            SELECT max(m.created_at) FROM messages m WHERE m.session_id = s.id
        ))
    """)
    op.alter_column("sessions", "last_active_at", nullable=False, server_default=sa.func.now())
    op.drop_index("ix_sessions_user_created", table_name="sessions")
    op.create_index("ix_sessions_user_activity_id", "sessions", ["user_id", "last_active_at", "id"])
    op.alter_column("messages", "content", nullable=True)


def downgrade() -> None:
    # PostgreSQL refuses this downgrade if any message still has a null body.
    op.alter_column("messages", "content", nullable=False)
    op.drop_index("ix_sessions_user_activity_id", table_name="sessions")
    op.create_index("ix_sessions_user_created", "sessions", ["user_id", "created_at"])
    op.drop_column("sessions", "last_active_at")
