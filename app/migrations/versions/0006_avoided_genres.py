"""Which genres somebody ruled out in the conversation, for every list that was made without them.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nobody could rule out anything before this, so for every earlier list the answer is known.
    op.execute("ALTER TABLE recommendation_snapshots ADD COLUMN avoided TEXT[] DEFAULT '{}' NOT NULL")


def downgrade() -> None:
    """Drops what people asked for: their next list would have those genres again. So it refuses if there is any."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    if not allowed and op.get_bind().exec_driver_sql(
            "SELECT EXISTS (SELECT FROM recommendation_snapshots WHERE avoided <> '{}')").scalar():
        raise RuntimeError("recommendation_snapshots has genres that people ruled out. "
                           "Back up the database, then add -x drop_data=yes.")
    op.execute("ALTER TABLE recommendation_snapshots DROP COLUMN avoided")
