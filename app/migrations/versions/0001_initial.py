"""Sessions, interaction history, media catalogue and versioned embeddings.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = r"""
CREATE TABLE embedding_spaces (
    embedding_model TEXT NOT NULL,
    model_version TEXT NOT NULL,
    embedding_dimension INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_embedding_spaces PRIMARY KEY (embedding_model, model_version),
    CONSTRAINT uq_embedding_spaces_dimension UNIQUE (embedding_model, model_version, embedding_dimension),
    CONSTRAINT ck_embedding_spaces_embedding_dimension CHECK (embedding_dimension BETWEEN 1 AND 16000)
);

CREATE TABLE media_items (
    item_key TEXT NOT NULL,
    domain TEXT NOT NULL,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    original_title TEXT,
    alternative_titles TEXT[] DEFAULT '{}' NOT NULL,
    description TEXT,
    genres TEXT[] DEFAULT '{}' NOT NULL,
    themes TEXT[] DEFAULT '{}' NOT NULL,
    tags TEXT[] DEFAULT '{}' NOT NULL,
    creators JSONB DEFAULT '[]' NOT NULL,
    studios TEXT[] DEFAULT '{}' NOT NULL,
    release_year INTEGER,
    family_id TEXT,
    quality_prior DOUBLE PRECISION,
    popularity DOUBLE PRECISION,
    rating_count BIGINT,
    episodes INTEGER,
    minutes INTEGER,
    platforms TEXT[] DEFAULT '{}' NOT NULL,
    metadata_json JSONB DEFAULT '{}' NOT NULL,
    provenance JSONB NOT NULL,
    schema_version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_media_items PRIMARY KEY (item_key),
    CONSTRAINT ck_media_items_item_key CHECK (item_key = domain || ':' || source || ':' || external_id AND domain ~ '^[a-z][a-z0-9_]*$' AND source ~ '^[^:\s]+$' AND external_id ~ '^\S+$'),
    CONSTRAINT ck_media_items_title CHECK (title <> ''),
    CONSTRAINT ck_media_items_episodes CHECK (episodes > 0),
    CONSTRAINT ck_media_items_minutes CHECK (minutes > 0),
    CONSTRAINT ck_media_items_rating_count CHECK (rating_count >= 0)
);

CREATE INDEX ix_media_items_domain_release_year ON media_items (domain, release_year);

CREATE INDEX ix_media_items_family_id ON media_items (family_id);

CREATE INDEX ix_media_items_genres ON media_items USING gin (genres);

CREATE INDEX ix_media_items_themes ON media_items USING gin (themes);

CREATE TABLE sessions (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    token_hash TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_sessions PRIMARY KEY (id),
    CONSTRAINT ck_sessions_state_version CHECK (state_version >= 0),
    CONSTRAINT uq_sessions_token_hash UNIQUE (token_hash)
);

CREATE TABLE idempotency_records (
    session_id UUID NOT NULL,
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    response JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_idempotency_records PRIMARY KEY (session_id, kind, key),
    CONSTRAINT ck_idempotency_records_kind CHECK (kind IN ('request', 'event')),
    CONSTRAINT fk_idempotency_records_sessions FOREIGN KEY(session_id) REFERENCES sessions (id)
);

CREATE TABLE media_embeddings (
    item_key TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    model_version TEXT NOT NULL,
    embedding_dimension INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    embedding VECTOR NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_media_embeddings PRIMARY KEY (item_key, embedding_model, model_version),
    CONSTRAINT fk_media_embeddings_embedding_spaces FOREIGN KEY(embedding_model, model_version, embedding_dimension) REFERENCES embedding_spaces (embedding_model, model_version, embedding_dimension),
    CONSTRAINT ck_media_embeddings_embedding_dimension CHECK (vector_dims(embedding) = embedding_dimension),
    CONSTRAINT ck_media_embeddings_embedding_norm CHECK (vector_norm(embedding) > 0),
    CONSTRAINT fk_media_embeddings_media_items FOREIGN KEY(item_key) REFERENCES media_items (item_key) ON DELETE CASCADE
);

CREATE TABLE media_relations (
    from_item_key TEXT NOT NULL,
    to_item_key TEXT NOT NULL,
    relation TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_media_relations PRIMARY KEY (from_item_key, to_item_key, relation),
    CONSTRAINT ck_media_relations_distinct CHECK (from_item_key <> to_item_key),
    CONSTRAINT ck_media_relations_relation CHECK (relation ~ '^[a-z][a-z_]*$'),
    CONSTRAINT fk_media_relations_from FOREIGN KEY(from_item_key) REFERENCES media_items (item_key) ON DELETE CASCADE,
    CONSTRAINT fk_media_relations_to FOREIGN KEY(to_item_key) REFERENCES media_items (item_key) ON DELETE CASCADE
);

CREATE INDEX ix_media_relations_to_item_key ON media_relations (to_item_key);

CREATE TABLE media_sources (
    item_key TEXT NOT NULL,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT,
    license TEXT,
    content_hash TEXT,
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_media_sources PRIMARY KEY (item_key, source, external_id),
    CONSTRAINT fk_media_sources_media_items FOREIGN KEY(item_key) REFERENCES media_items (item_key) ON DELETE CASCADE
);

CREATE INDEX ix_media_sources_source_external_id ON media_sources (source, external_id);

CREATE TABLE recommendation_snapshots (
    session_id UUID NOT NULL,
    snapshot_id TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    filters JSONB NOT NULL,
    item_limit INTEGER NOT NULL,
    engine TEXT NOT NULL,
    model_version TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_recommendation_snapshots PRIMARY KEY (session_id, snapshot_id),
    CONSTRAINT uq_recommendation_snapshots_session_id_state_version UNIQUE (session_id, state_version),
    CONSTRAINT ck_recommendation_snapshots_state_version CHECK (state_version > 0),
    CONSTRAINT fk_recommendation_snapshots_sessions FOREIGN KEY(session_id) REFERENCES sessions (id)
);

CREATE TABLE snapshot_items (
    session_id UUID NOT NULL,
    snapshot_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    title TEXT NOT NULL,
    score DOUBLE PRECISION NOT NULL,
    evidence TEXT[] NOT NULL,
    details JSONB NOT NULL,
    CONSTRAINT pk_snapshot_items PRIMARY KEY (session_id, snapshot_id, position),
    CONSTRAINT uq_snapshot_items_session_id_snapshot_id_item_key UNIQUE (session_id, snapshot_id, item_key),
    CONSTRAINT fk_snapshot_items_recommendation_snapshots FOREIGN KEY(session_id, snapshot_id) REFERENCES recommendation_snapshots (session_id, snapshot_id),
    CONSTRAINT ck_snapshot_items_position CHECK (position > 0),
    CONSTRAINT ck_snapshot_items_item_key CHECK (item_key ~ '^[a-z][a-z0-9_]*:[^:\s]+:\S+$'),
    CONSTRAINT ck_snapshot_items_score CHECK (score > '-Infinity' AND score < 'Infinity')
);

CREATE TABLE impressions (
    session_id UUID NOT NULL,
    snapshot_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    visible_ms INTEGER,
    exposed_at TIMESTAMP WITH TIME ZONE,
    received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_impressions PRIMARY KEY (session_id, snapshot_id, item_key),
    CONSTRAINT fk_impressions_snapshot_items FOREIGN KEY(session_id, snapshot_id, item_key) REFERENCES snapshot_items (session_id, snapshot_id, item_key),
    CONSTRAINT ck_impressions_visible_ms CHECK (visible_ms >= 0)
);

CREATE TABLE interaction_events (
    session_id UUID NOT NULL,
    event_id TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    action TEXT NOT NULL,
    item_key TEXT,
    title TEXT,
    snapshot_id TEXT,
    target_event_id TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_interaction_events PRIMARY KEY (session_id, event_id),
    CONSTRAINT uq_interaction_events_session_id_state_version UNIQUE (session_id, state_version),
    CONSTRAINT uq_interaction_events_session_id_target_event_id UNIQUE (session_id, target_event_id),
    CONSTRAINT fk_interaction_events_interaction_events FOREIGN KEY(session_id, target_event_id) REFERENCES interaction_events (session_id, event_id),
    CONSTRAINT fk_interaction_events_snapshot_items FOREIGN KEY(session_id, snapshot_id, item_key) REFERENCES snapshot_items (session_id, snapshot_id, item_key),
    CONSTRAINT ck_interaction_events_shape CHECK (CASE WHEN action = 'undo' THEN target_event_id IS NOT NULL AND num_nonnulls(item_key, title, snapshot_id) = 0 ELSE action IN ('watched', 'like', 'save', 'skip') AND target_event_id IS NULL AND num_nonnulls(item_key, title, snapshot_id) = 3 END),
    CONSTRAINT fk_interaction_events_sessions FOREIGN KEY(session_id) REFERENCES sessions (id)
);
"""

# History is never edited. Deleting it takes a deliberate `SET LOCAL prism.allow_purge = 'on'`,
# which leaves room for retention rules and deletion requests.
HISTORY = ("recommendation_snapshots", "snapshot_items", "interaction_events", "impressions")
APPEND_ONLY = """
CREATE FUNCTION prism_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'UPDATE' AND current_setting('prism.allow_purge', true) = 'on' THEN
        RETURN CASE WHEN TG_LEVEL = 'ROW' THEN OLD END;
    END IF;
    RAISE EXCEPTION '% on % is not allowed: the table is append-only', TG_OP, TG_TABLE_NAME;
END $$;
"""


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(TABLES)
    op.execute(APPEND_ONLY)
    for table in HISTORY:
        op.execute(f"CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION prism_append_only()")
        op.execute(f"CREATE TRIGGER no_truncate BEFORE TRUNCATE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION prism_append_only()")


def downgrade() -> None:
    """Drops every Prism table, so it refuses to run on a database that holds data."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    for table in ("sessions", "media_items", "embedding_spaces"):
        if not allowed and op.get_bind().exec_driver_sql(f"SELECT EXISTS (SELECT FROM {table})").scalar():
            raise RuntimeError(f"{table} is not empty. Back up the database, then add -x drop_data=yes.")
    op.execute("""DROP TABLE
        interaction_events, impressions, snapshot_items, recommendation_snapshots, media_sources,
        media_relations, media_embeddings, idempotency_records, sessions, media_items, embedding_spaces""")
    op.execute("DROP FUNCTION prism_append_only")
    # The vector extension stays: other schemas in this database may use it.
