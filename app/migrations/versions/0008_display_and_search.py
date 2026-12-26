"""Lists in a chosen language, searches by title that a like can refer to, and an offer that waits for a yes.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

# Names get versions, like the entries of the catalogue. A list says which revision its titles come from, so it can
# be computed again after somebody corrected a name. Removing the names of a source still deletes all versions.
TITLES = r"""
CREATE TABLE title_revisions (
    revision BIGINT NOT NULL,
    action TEXT NOT NULL,
    source TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_title_revisions PRIMARY KEY (revision),
    CONSTRAINT ck_title_revisions_action CHECK (action IN ('create', 'import', 'remove')),
    CONSTRAINT ck_title_revisions_source CHECK ((action = 'create') = (source IS NULL))
);
INSERT INTO title_revisions (revision, action) VALUES (0, 'create');
INSERT INTO title_revisions (revision, action, source)
    SELECT row_number() OVER (ORDER BY source), 'import', source FROM (SELECT DISTINCT source FROM localized_titles) known;
ALTER TABLE localized_titles ADD COLUMN from_revision BIGINT, ADD COLUMN to_revision BIGINT;
UPDATE localized_titles t SET from_revision = r.revision FROM title_revisions r WHERE r.source = t.source;
ALTER TABLE localized_titles
    ALTER COLUMN from_revision SET NOT NULL,
    DROP COLUMN updated_at,
    DROP CONSTRAINT pk_localized_titles,
    ADD CONSTRAINT pk_localized_titles PRIMARY KEY (item_key, from_revision),
    ADD CONSTRAINT fk_localized_titles_from FOREIGN KEY(from_revision) REFERENCES title_revisions (revision),
    ADD CONSTRAINT fk_localized_titles_to FOREIGN KEY(to_revision) REFERENCES title_revisions (revision),
    ADD CONSTRAINT ck_localized_titles_to_revision CHECK (to_revision > from_revision);
CREATE UNIQUE INDEX uq_localized_titles_current ON localized_titles (item_key) WHERE to_revision IS NULL;
"""

# Nobody could choose a language before this, so for every earlier list there is nothing to say.
LISTS = """
ALTER TABLE recommendation_snapshots
    ADD COLUMN display_locale TEXT,
    ADD COLUMN display_policy TEXT,
    ADD COLUMN title_revision BIGINT,
    ADD CONSTRAINT fk_recommendation_snapshots_title_revisions FOREIGN KEY(title_revision)
        REFERENCES title_revisions (revision),
    ADD CONSTRAINT ck_recommendation_snapshots_display
        CHECK (num_nonnulls(display_locale, display_policy, title_revision) IN (0, 3));
ALTER TABLE sessions ADD COLUMN offer JSONB;
"""

# What was searched for is not kept, only what was found: that is what a like has to refer to.
SEARCHES = r"""
CREATE TABLE searches (
    session_id UUID NOT NULL,
    search_id TEXT NOT NULL,
    display_locale TEXT NOT NULL,
    display_policy TEXT NOT NULL,
    title_revision BIGINT NOT NULL,
    catalog_revision BIGINT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_searches PRIMARY KEY (session_id, search_id),
    CONSTRAINT fk_searches_sessions FOREIGN KEY(session_id) REFERENCES sessions (id),
    CONSTRAINT fk_searches_title_revisions FOREIGN KEY(title_revision) REFERENCES title_revisions (revision),
    CONSTRAINT fk_searches_catalog_revisions FOREIGN KEY(catalog_revision) REFERENCES catalog_revisions (revision)
);
CREATE TABLE search_hits (
    session_id UUID NOT NULL,
    search_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    title TEXT NOT NULL,
    CONSTRAINT pk_search_hits PRIMARY KEY (session_id, search_id, item_key),
    CONSTRAINT fk_search_hits_searches FOREIGN KEY(session_id, search_id)
        REFERENCES searches (session_id, search_id) ON DELETE CASCADE,
    CONSTRAINT ck_search_hits_item_key CHECK (item_key ~ '^[a-z][a-z0-9_]*:[^:\s]+:\S+$'),
    CONSTRAINT ck_search_hits_title CHECK (title ~ '\S')
);
ALTER TABLE interaction_events
    ADD COLUMN search_id TEXT,
    ADD CONSTRAINT fk_interaction_events_search_hits FOREIGN KEY(session_id, search_id, item_key)
        REFERENCES search_hits (session_id, search_id, item_key),
    DROP CONSTRAINT ck_interaction_events_shape,
    ADD CONSTRAINT ck_interaction_events_shape CHECK (CASE WHEN action = 'undo'
        THEN target_event_id IS NOT NULL AND num_nonnulls(item_key, title, snapshot_id, search_id) = 0
        ELSE action IN ('watched', 'like', 'save', 'skip') AND target_event_id IS NULL
        AND num_nonnulls(item_key, title) = 2 AND num_nonnulls(snapshot_id, search_id) = 1
        AND (search_id IS NULL OR action = 'like') END);
"""

BEFORE = """
ALTER TABLE interaction_events
    DROP CONSTRAINT ck_interaction_events_shape,
    DROP COLUMN search_id,
    ADD CONSTRAINT ck_interaction_events_shape CHECK (CASE WHEN action = 'undo'
        THEN target_event_id IS NOT NULL AND num_nonnulls(item_key, title, snapshot_id) = 0
        ELSE action IN ('watched', 'like', 'save', 'skip')
        AND target_event_id IS NULL AND num_nonnulls(item_key, title, snapshot_id) = 3 END);
DROP TABLE search_hits;
DROP TABLE searches;
ALTER TABLE sessions DROP COLUMN offer;
ALTER TABLE recommendation_snapshots DROP COLUMN display_locale, DROP COLUMN display_policy, DROP COLUMN title_revision;
ALTER TABLE localized_titles
    DROP CONSTRAINT pk_localized_titles,
    ADD CONSTRAINT pk_localized_titles PRIMARY KEY (item_key),
    ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    DROP COLUMN from_revision,
    DROP COLUMN to_revision;
UPDATE localized_titles SET updated_at = created_at;
DROP TABLE title_revisions;
"""

LOST = {
    "likes that came from a search": "SELECT EXISTS (SELECT FROM interaction_events WHERE search_id IS NOT NULL)",
    "lists in a chosen language": "SELECT EXISTS (SELECT FROM recommendation_snapshots WHERE display_locale IS NOT NULL)",
    "names that were corrected since": "SELECT EXISTS (SELECT FROM localized_titles WHERE to_revision IS NOT NULL)",
}


def upgrade() -> None:
    for statements in (TITLES, LISTS, SEARCHES):
        op.execute(statements)
    # What was found is never changed. It may be deleted once it is too old to use, unless a like refers to it.
    for table in ("searches", "search_hits"):
        op.execute(f"CREATE TRIGGER append_only BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
    op.execute("CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON title_revisions "
               "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
    op.execute("CREATE TRIGGER no_truncate BEFORE TRUNCATE ON title_revisions "
               "FOR EACH STATEMENT EXECUTE FUNCTION prism_append_only()")


def downgrade() -> None:
    """The version before cannot say any of this, so it refuses if there is something to lose."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    db = op.get_bind()
    lost = [what for what, query in LOST.items() if db.exec_driver_sql(query).scalar()]
    if lost and not allowed:
        raise RuntimeError(f"The database has {', '.join(lost)}. Back it up, then add -x drop_data=yes.")
    op.execute("SET LOCAL prism.allow_purge = 'on'")
    op.execute("DELETE FROM interaction_events u USING interaction_events e WHERE e.search_id IS NOT NULL "
               "AND (u.session_id, u.target_event_id) = (e.session_id, e.event_id)")
    op.execute("DELETE FROM interaction_events WHERE search_id IS NOT NULL")
    op.execute("SET LOCAL prism.allow_purge = 'off'")
    op.execute("DELETE FROM localized_titles WHERE to_revision IS NOT NULL")
    op.execute(BEFORE)
