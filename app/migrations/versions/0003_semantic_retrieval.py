"""Which text of an approved item may be embedded, and vectors that can be searched by domain.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Unknown for items that were approved with semantic fields before this. Until they are approved
    # again, no vector can be imported or found for them. The text is built by Python code, and a
    # migration must not depend on what that code does later.
    op.execute(r"""
        ALTER TABLE catalog_entries
            ADD COLUMN semantic_hash TEXT,
            ADD CONSTRAINT ck_catalog_entries_semantic_hash CHECK (semantic_hash IS NULL OR semantic_hash ~ '^[0-9a-f]{64}$' AND semantic_fields <> '{}')""")
    op.execute(r"""
        ALTER TABLE media_embeddings
            ADD COLUMN domain TEXT GENERATED ALWAYS AS (split_part(item_key, ':', 1)) STORED NOT NULL,
            ADD CONSTRAINT ck_media_embeddings_research CHECK (split_part(item_key, ':', 2) !~* '^(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[_-]?compass)')""")


def downgrade() -> None:
    """Also drops the HNSW indexes, because they are divided by domain. The vectors stay."""
    op.execute("ALTER TABLE media_embeddings DROP CONSTRAINT ck_media_embeddings_research, DROP COLUMN domain")
    op.execute("ALTER TABLE catalog_entries DROP COLUMN semantic_hash")
