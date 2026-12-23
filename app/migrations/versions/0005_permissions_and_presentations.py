"""What each source may be used for, and what is only shown to people.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

# Nothing is filled in for what is already stored: nobody was asked about it before this.
TABLES = r"""
CREATE TABLE source_permissions (
    decision BIGINT GENERATED ALWAYS AS IDENTITY,
    source TEXT NOT NULL,
    use TEXT NOT NULL,
    allowed BOOLEAN NOT NULL,
    basis TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    terms_url TEXT,
    terms_dated DATE,
    valid_until DATE,
    max_age_days INTEGER,
    notice TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_source_permissions PRIMARY KEY (decision),
    CONSTRAINT ck_source_permissions_source CHECK (source ~ '^[a-z0-9_-]+$'),
    CONSTRAINT ck_source_permissions_use CHECK (use IN ('store', 'display', 'embed', 'redistribute', 'train', 'image')),
    CONSTRAINT ck_source_permissions_basis CHECK (basis ~ '\S' AND decided_by ~ '\S'),
    CONSTRAINT ck_source_permissions_max_age_days CHECK (max_age_days > 0),
    CONSTRAINT ck_source_permissions_conditions CHECK (allowed OR num_nonnulls(valid_until, max_age_days, notice) = 0),
    CONSTRAINT ck_source_permissions_research CHECK (NOT allowed OR source !~* '^(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[_-]?compass)')
);

CREATE INDEX ix_source_permissions_source_use_decision ON source_permissions (source, use, decision);

CREATE TABLE media_presentations (
    item_key TEXT NOT NULL,
    source TEXT NOT NULL,
    original_title TEXT,
    original_language TEXT,
    release_year INTEGER,
    provenance JSONB NOT NULL,
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_media_presentations PRIMARY KEY (item_key, source),
    CONSTRAINT fk_media_presentations_media_items FOREIGN KEY(item_key) REFERENCES media_items (item_key) ON DELETE CASCADE,
    CONSTRAINT ck_media_presentations_source CHECK (source ~ '^[a-z0-9_-]+$'),
    CONSTRAINT ck_media_presentations_original_title CHECK (original_title ~ '\S'),
    CONSTRAINT ck_media_presentations_content CHECK (num_nonnulls(original_title, original_language, release_year) > 0),
    CONSTRAINT ck_media_presentations_research CHECK (source !~* '^(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[_-]?compass)')
);

CREATE INDEX ix_media_presentations_source ON media_presentations (source);
"""


def upgrade() -> None:
    op.execute(TABLES)
    # A later decision replaces an earlier one, and both stay on record.
    op.execute("CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON source_permissions "
               "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
    op.execute("CREATE TRIGGER no_truncate BEFORE TRUNCATE ON source_permissions "
               "FOR EACH STATEMENT EXECUTE FUNCTION prism_append_only()")


def downgrade() -> None:
    """Drops decisions and imported material, so it refuses if there are any."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    for table in ("source_permissions", "media_presentations"):
        if not allowed and op.get_bind().exec_driver_sql(f"SELECT EXISTS (SELECT FROM {table})").scalar():
            raise RuntimeError(f"{table} is not empty. Back up the database, then add -x drop_data=yes.")
    op.execute("DROP TABLE source_permissions, media_presentations")
