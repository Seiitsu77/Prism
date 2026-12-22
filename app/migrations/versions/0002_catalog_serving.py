"""The approved catalogue that recommendations are served from, and what ranked each list.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = r"""
CREATE TABLE catalog_revisions (
    revision BIGINT NOT NULL,
    action TEXT NOT NULL,
    basis TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_catalog_revisions PRIMARY KEY (revision),
    CONSTRAINT ck_catalog_revisions_action CHECK (action IN ('create', 'approve', 'withdraw')),
    CONSTRAINT ck_catalog_revisions_basis CHECK (basis ~ '\S')
);

INSERT INTO catalog_revisions (revision, action, basis) VALUES (0, 'create', 'empty catalogue');

CREATE TABLE catalog_entries (
    item_key TEXT NOT NULL,
    from_revision BIGINT NOT NULL,
    to_revision BIGINT,
    domain TEXT NOT NULL,
    labels TEXT[] NOT NULL,
    episodes INTEGER,
    minutes INTEGER,
    semantic_fields TEXT[] DEFAULT '{}' NOT NULL,
    record JSONB NOT NULL,
    CONSTRAINT pk_catalog_entries PRIMARY KEY (item_key, from_revision),
    CONSTRAINT fk_catalog_entries_media_items FOREIGN KEY(item_key) REFERENCES media_items (item_key),
    CONSTRAINT fk_catalog_entries_from FOREIGN KEY(from_revision) REFERENCES catalog_revisions (revision),
    CONSTRAINT fk_catalog_entries_to FOREIGN KEY(to_revision) REFERENCES catalog_revisions (revision),
    CONSTRAINT ck_catalog_entries_to_revision CHECK (to_revision > from_revision),
    CONSTRAINT ck_catalog_entries_record CHECK (record @> jsonb_build_object('item_key', item_key, 'domain', domain, 'episodes', episodes, 'minutes', minutes)),
    CONSTRAINT ck_catalog_entries_research CHECK (split_part(item_key, ':', 2) !~* '^movielens' AND NOT record ? 'research_only')
);

CREATE UNIQUE INDEX uq_catalog_entries_current ON catalog_entries (item_key) WHERE to_revision IS NULL;

CREATE INDEX ix_catalog_entries_domain_episodes_minutes ON catalog_entries (domain, episodes, minutes) INCLUDE (item_key, from_revision) WHERE to_revision IS NULL;

CREATE INDEX ix_catalog_entries_labels ON catalog_entries USING gin (labels) WHERE to_revision IS NULL;

ALTER TABLE recommendation_snapshots
    ADD COLUMN catalog_revision BIGINT,
    ADD COLUMN config_revision TEXT,
    ADD COLUMN ranked_at TIMESTAMP WITH TIME ZONE,
    ADD CONSTRAINT fk_recommendation_snapshots_catalog_revisions FOREIGN KEY(catalog_revision) REFERENCES catalog_revisions (revision);
"""

# An approved version never changes. The only update allowed is to end it, once.
CLOSE_ONLY = """
CREATE FUNCTION prism_close_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.to_revision IS NULL AND NEW.to_revision IS NOT NULL
       AND to_jsonb(NEW) - 'to_revision' = to_jsonb(OLD) - 'to_revision' THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'UPDATE on % is not allowed: approved versions never change', TG_TABLE_NAME;
END $$;
"""


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(CLOSE_ONLY)
    op.execute("CREATE TRIGGER close_only BEFORE UPDATE ON catalog_entries "
               "FOR EACH ROW EXECUTE FUNCTION prism_close_only()")
    op.execute("CREATE TRIGGER append_only BEFORE DELETE ON catalog_entries "
               "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
    op.execute("CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON catalog_revisions "
               "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
    for table in ("catalog_entries", "catalog_revisions"):
        op.execute(f"CREATE TRIGGER no_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION prism_append_only()")


def downgrade() -> None:
    """Drops approvals and what is known about past lists, so it refuses if there are any."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    for table in ("catalog_entries", "recommendation_snapshots"):
        if not allowed and op.get_bind().exec_driver_sql(f"SELECT EXISTS (SELECT FROM {table})").scalar():
            raise RuntimeError(f"{table} is not empty. Back up the database, then add -x drop_data=yes.")
    op.execute("ALTER TABLE recommendation_snapshots "
               "DROP COLUMN catalog_revision, DROP COLUMN config_revision, DROP COLUMN ranked_at")
    op.execute("DROP TABLE catalog_entries, catalog_revisions")
    op.execute("DROP FUNCTION prism_close_only")
