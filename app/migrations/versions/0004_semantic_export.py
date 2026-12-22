"""Whether the semantic text of an approved item may leave the database.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nobody was asked before this, so for everything approved so far the answer is no.
    op.execute("""
        ALTER TABLE catalog_entries
            ADD COLUMN semantic_export BOOLEAN DEFAULT false NOT NULL,
            ADD CONSTRAINT ck_catalog_entries_semantic_export CHECK (NOT semantic_export OR semantic_fields <> '{}')""")


def downgrade() -> None:
    """Drops decisions of the reviewers, which cannot be worked out again, so it refuses if there are any."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    if not allowed and op.get_bind().exec_driver_sql(
            "SELECT EXISTS (SELECT FROM catalog_entries WHERE semantic_export)").scalar():
        raise RuntimeError("catalog_entries has export permissions. Back up the database, then add -x drop_data=yes.")
    op.execute("ALTER TABLE catalog_entries DROP COLUMN semantic_export")
