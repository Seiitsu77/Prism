"""Table definitions for queries. docs/agent/database.md explains the design.

The migrations are the source of truth for a real database. tests/integration/postgres checks that
both agree.
"""
from __future__ import annotations

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSON, JSONB, UUID

metadata = MetaData(naming_convention={
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
})

# domain:source:id. New domains need no migration; the API decides which ones it serves.
ITEM_KEY = r"'^[a-z][a-z0-9_]*:[^:\s]+:\S+$'"
# As in app/catalog/records.py: licensed for research only.
RESEARCH = "'^(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[_-]?compass)'"


def _now(name: str) -> Column:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


def _session() -> Column:
    return Column("session_id", UUID(as_uuid=True), ForeignKey("sessions.id"), nullable=False)


def _labels(name: str) -> Column:
    return Column(name, ARRAY(Text), nullable=False, server_default=text("'{}'"))


# Sessions and what happened in them

sessions = Table(
    "sessions", metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
    # SHA-256 of the cookie, so a leaked table cannot be used to take over sessions.
    Column("token_hash", Text, nullable=False, unique=True),
    Column("state_version", Integer, nullable=False),
    # What the last answer in the conversation offered to look for. A plain yes accepts it, and anything else ends it.
    Column("offer", JSONB),
    _now("created_at"),
    _now("last_seen_at"),
    CheckConstraint("state_version >= 0", name="state_version"),
)

recommendation_snapshots = Table(
    "recommendation_snapshots", metadata,
    _session(),
    Column("snapshot_id", Text, nullable=False),
    # Every write produces one list, so the current one is the one at the session's version.
    Column("state_version", Integer, nullable=False),
    Column("filters", JSONB, nullable=False),
    Column("item_limit", Integer, nullable=False),
    # Genres that movies are not to have. Not among the filters, because those are the client's.
    _labels("avoided"),
    # What ranked it. Null means unknown, or for the catalogue: the one that comes with the engine.
    Column("engine", Text, nullable=False),
    Column("model_version", Text),
    Column("catalog_revision", BigInteger, ForeignKey("catalog_revisions.revision")),
    Column("config_revision", Text),
    # The application's time, which decides whether a skip still counts. created_at is the database's.
    Column("ranked_at", DateTime(timezone=True)),
    # The language that was asked for, the rules that chose the titles, and the names they chose from. Null if the
    # client did not ask for a language: then the titles are those of the catalogue.
    Column("display_locale", Text),
    Column("display_policy", Text),
    Column("title_revision", BigInteger, ForeignKey("title_revisions.revision")),
    _now("created_at"),
    PrimaryKeyConstraint("session_id", "snapshot_id"),
    UniqueConstraint("session_id", "state_version"),
    CheckConstraint("state_version > 0", name="state_version"),
    CheckConstraint("num_nonnulls(display_locale, display_policy, title_revision) IN (0, 3)", name="display"),
)

# What the server returned. This says nothing about whether anyone saw it: see impressions.
snapshot_items = Table(
    "snapshot_items", metadata,
    Column("session_id", UUID(as_uuid=True), nullable=False),
    Column("snapshot_id", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("item_key", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("score", Double, nullable=False),
    Column("evidence", ARRAY(Text), nullable=False),
    # Domain-specific fields, such as episodes or minutes.
    Column("details", JSONB, nullable=False),
    PrimaryKeyConstraint("session_id", "snapshot_id", "position"),
    UniqueConstraint("session_id", "snapshot_id", "item_key"),
    ForeignKeyConstraint(["session_id", "snapshot_id"],
                         ["recommendation_snapshots.session_id", "recommendation_snapshots.snapshot_id"]),
    CheckConstraint("position > 0", name="position"),
    CheckConstraint(f"item_key ~ {ITEM_KEY}", name="item_key"),
    # NaN sorts above infinity in PostgreSQL, so this rejects it too.
    CheckConstraint("score > '-Infinity' AND score < 'Infinity'", name="score"),
)

# What somebody found by title. What they typed is not in here. A like can refer to it until it expires, and as long
# as one does it stays. The rest is deleted by the session's next searches.
searches = Table(
    "searches", metadata,
    _session(),
    Column("search_id", Text, nullable=False),
    Column("display_locale", Text, nullable=False),
    Column("display_policy", Text, nullable=False),
    Column("title_revision", BigInteger, ForeignKey("title_revisions.revision"), nullable=False),
    Column("catalog_revision", BigInteger, ForeignKey("catalog_revisions.revision"), nullable=False),
    _now("created_at"),
    # By the application's clock, like ranked_at.
    Column("expires_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("session_id", "search_id"),
)

search_hits = Table(
    "search_hits", metadata,
    Column("session_id", UUID(as_uuid=True), nullable=False),
    Column("search_id", Text, nullable=False),
    Column("item_key", Text, nullable=False),
    # As it was shown.
    Column("title", Text, nullable=False),
    PrimaryKeyConstraint("session_id", "search_id", "item_key"),
    ForeignKeyConstraint(["session_id", "search_id"], ["searches.session_id", "searches.search_id"], ondelete="CASCADE"),
    CheckConstraint(f"item_key ~ {ITEM_KEY}", name="item_key"),
    CheckConstraint(r"title ~ '\S'", name="title"),
)

interaction_events = Table(
    "interaction_events", metadata,
    _session(),
    Column("event_id", Text, nullable=False),
    # The version this event produced. It orders the events of a session.
    Column("state_version", Integer, nullable=False),
    Column("action", Text, nullable=False),
    Column("item_key", Text),
    Column("title", Text),
    # Where the item was: in a list, or, only for a like, among what a search had found.
    Column("snapshot_id", Text),
    Column("search_id", Text),
    Column("target_event_id", Text),
    _now("created_at"),
    PrimaryKeyConstraint("session_id", "event_id"),
    UniqueConstraint("session_id", "state_version"),
    # An event is undone at most once, and only within its own session.
    UniqueConstraint("session_id", "target_event_id"),
    ForeignKeyConstraint(["session_id", "target_event_id"],
                         ["interaction_events.session_id", "interaction_events.event_id"]),
    # Feedback is about an item that this session was actually given.
    ForeignKeyConstraint(["session_id", "snapshot_id", "item_key"],
                         ["snapshot_items.session_id", "snapshot_items.snapshot_id", "snapshot_items.item_key"]),
    ForeignKeyConstraint(["session_id", "search_id", "item_key"],
                         ["search_hits.session_id", "search_hits.search_id", "search_hits.item_key"]),
    CheckConstraint(
        "CASE WHEN action = 'undo' "
        "THEN target_event_id IS NOT NULL AND num_nonnulls(item_key, title, snapshot_id, search_id) = 0 "
        "ELSE action IN ('watched', 'like', 'save', 'skip') AND target_event_id IS NULL "
        "AND num_nonnulls(item_key, title) = 2 AND num_nonnulls(snapshot_id, search_id) = 1 "
        "AND (search_id IS NULL OR action = 'like') END",
        name="shape"),
)

# Written only when a client reports that an item was on screen. No endpoint does so yet.
impressions = Table(
    "impressions", metadata,
    Column("session_id", UUID(as_uuid=True), nullable=False),
    Column("snapshot_id", Text, nullable=False),
    Column("item_key", Text, nullable=False),
    Column("visible_ms", Integer),
    Column("exposed_at", DateTime(timezone=True)),
    _now("received_at"),
    PrimaryKeyConstraint("session_id", "snapshot_id", "item_key"),
    ForeignKeyConstraint(["session_id", "snapshot_id", "item_key"],
                         ["snapshot_items.session_id", "snapshot_items.snapshot_id", "snapshot_items.item_key"]),
    CheckConstraint("visible_ms >= 0", name="visible_ms"),
)

idempotency_records = Table(
    "idempotency_records", metadata,
    _session(),
    Column("kind", Text, nullable=False),
    Column("key", Text, nullable=False),
    # A hash, because a chat request contains what the user said.
    Column("fingerprint", Text, nullable=False),
    # The version answered with. The feedback of that moment is rebuilt from the events.
    Column("state_version", Integer, nullable=False),
    # JSON keeps the original key order. JSONB would not, and a replay should be identical.
    Column("response", JSON, nullable=False),
    _now("created_at"),
    PrimaryKeyConstraint("session_id", "kind", "key"),
    CheckConstraint("kind IN ('request', 'event')", name="kind"),
)

# Media catalogue

media_items = Table(
    "media_items", metadata,
    Column("item_key", Text, primary_key=True),
    Column("domain", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("external_id", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("original_title", Text),
    _labels("alternative_titles"),
    Column("description", Text),
    _labels("genres"),
    _labels("themes"),
    _labels("tags"),
    Column("creators", JSONB, nullable=False, server_default=text("'[]'")),
    _labels("studios"),
    Column("release_year", Integer),
    Column("family_id", Text),
    Column("quality_prior", Double),
    Column("popularity", Double),
    Column("rating_count", BigInteger),
    Column("episodes", Integer),
    Column("minutes", Integer),
    _labels("platforms"),
    Column("metadata_json", JSONB, nullable=False, server_default=text("'{}'")),
    Column("provenance", JSONB, nullable=False),
    Column("schema_version", Integer, nullable=False),
    _now("created_at"),
    _now("updated_at"),
    # Each part is checked on its own, so that a key can only be split in one way.
    CheckConstraint(r"item_key = domain || ':' || source || ':' || external_id AND domain ~ '^[a-z][a-z0-9_]*$' "
                    r"AND source ~ '^[^:\s]+$' AND external_id ~ '^\S+$'", name="item_key"),
    CheckConstraint("title <> ''", name="title"),
    CheckConstraint("episodes > 0", name="episodes"),
    CheckConstraint("minutes > 0", name="minutes"),
    CheckConstraint("rating_count >= 0", name="rating_count"),
    Index(None, "domain", "release_year"),
    Index(None, "family_id"),
    Index(None, "genres", postgresql_using="gin"),
    Index(None, "themes", postgresql_using="gin"),
)

# Every upstream record behind an item, including the same work in other databases.
media_sources = Table(
    "media_sources", metadata,
    Column("item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE"), nullable=False),
    Column("source", Text, nullable=False),
    Column("external_id", Text, nullable=False),
    Column("url", Text),
    Column("license", Text),
    Column("content_hash", Text),
    Column("retrieved_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("item_key", "source", "external_id"),
    Index(None, "source", "external_id"),
)

# Read as: from_item_key has <relation> to_item_key, e.g. (season 2, "sequel_of", season 1).
media_relations = Table(
    "media_relations", metadata,
    Column("from_item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE",
                                             name="fk_media_relations_from"), nullable=False),
    Column("to_item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE",
                                           name="fk_media_relations_to"), nullable=False),
    Column("relation", Text, nullable=False),
    Column("source", Text, nullable=False),
    _now("created_at"),
    PrimaryKeyConstraint("from_item_key", "to_item_key", "relation"),
    CheckConstraint("from_item_key <> to_item_key", name="distinct"),
    CheckConstraint("relation ~ '^[a-z][a-z_]*$'", name="relation"),
    Index(None, "to_item_key"),
)

# What people are shown about an item and nothing is computed from. It has rows of its own for every
# source, so that all material of one source can be removed at once.
media_presentations = Table(
    "media_presentations", metadata,
    Column("item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE"), nullable=False),
    Column("source", Text, nullable=False),
    Column("original_title", Text),
    Column("original_language", Text),
    Column("release_year", Integer),
    Column("provenance", JSONB, nullable=False),
    # Also part of the provenance. A limit on how long data may be kept counts from here.
    Column("retrieved_at", DateTime(timezone=True), nullable=False),
    _now("created_at"),
    _now("updated_at"),
    PrimaryKeyConstraint("item_key", "source"),
    CheckConstraint("source ~ '^[a-z0-9_-]+$'", name="source"),
    CheckConstraint(r"original_title ~ '\S'", name="original_title"),
    CheckConstraint("num_nonnulls(original_title, original_language, release_year) > 0", name="content"),
    CheckConstraint(f"source !~* {RESEARCH}", name="research"),
    Index(None, "source"),
)

# Every change to the names below, in order. The highest revision is the current one.
title_revisions = Table(
    "title_revisions", metadata,
    Column("revision", BigInteger, primary_key=True, autoincrement=False),
    Column("action", Text, nullable=False),
    Column("source", Text),
    _now("created_at"),
    CheckConstraint("action IN ('create', 'import', 'remove')", name="action"),
    CheckConstraint("(action = 'create') = (source IS NULL)", name="source"),
)

# The names of films in simplified Chinese (mainland China) and in English. They are searched and shown, and nothing is
# computed from them. One row per version, in use from from_revision until before to_revision. Unlike the catalogue,
# this forgets: removing the names of a source deletes every version.
localized_titles = Table(
    "localized_titles", metadata,
    Column("item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE"), nullable=False),
    Column("from_revision", BigInteger, ForeignKey("title_revisions.revision", name="fk_localized_titles_from"),
           nullable=False),
    Column("to_revision", BigInteger, ForeignKey("title_revisions.revision", name="fk_localized_titles_to")),
    Column("source", Text, nullable=False),
    # Of the catalogue that the names were checked against.
    Column("snapshot", Text, nullable=False),
    # Null if it is known that there is none. An item without a row has not been looked at.
    Column("title_zh_cn", Text),
    Column("title_en", Text),
    _now("created_at"),
    PrimaryKeyConstraint("item_key", "from_revision"),
    CheckConstraint("to_revision > from_revision", name="to_revision"),
    CheckConstraint("source ~ '^[a-z0-9_-]+$'", name="source"),
    CheckConstraint(r"snapshot ~ '\S'", name="snapshot"),
    CheckConstraint(r"title_zh_cn ~ '\S' AND char_length(title_zh_cn) <= 300", name="title_zh_cn"),
    CheckConstraint(r"title_en ~ '\S' AND char_length(title_en) <= 300", name="title_en"),
    CheckConstraint(f"source !~* {RESEARCH}", name="research"),
    Index("uq_localized_titles_current", "item_key", unique=True, postgresql_where=text("to_revision IS NULL")),
)

# What each source may be used for. The latest decision about a use counts, and none means no.
source_permissions = Table(
    "source_permissions", metadata,
    Column("decision", BigInteger, Identity(always=True), primary_key=True),
    Column("source", Text, nullable=False),
    Column("use", Text, nullable=False),
    Column("allowed", Boolean, nullable=False),
    # Why, and in which role somebody decided it. Not a name.
    Column("basis", Text, nullable=False),
    Column("decided_by", Text, nullable=False),
    Column("terms_url", Text),
    Column("terms_dated", Date),
    # Conditions. app/catalog/permissions.py refuses those that the application cannot meet yet.
    Column("valid_until", Date),
    Column("max_age_days", Integer),
    Column("notice", Text),
    _now("created_at"),
    CheckConstraint("source ~ '^[a-z0-9_-]+$'", name="source"),
    CheckConstraint("use IN ('store', 'display', 'embed', 'redistribute', 'train', 'image')", name="use"),
    CheckConstraint(r"basis ~ '\S' AND decided_by ~ '\S'", name="basis"),
    CheckConstraint("max_age_days > 0", name="max_age_days"),
    CheckConstraint("allowed OR num_nonnulls(valid_until, max_age_days, notice) = 0", name="conditions"),
    CheckConstraint(f"NOT allowed OR source !~* {RESEARCH}", name="research"),
    Index(None, "source", "use", "decision"),
)

# The approved catalogue. Recommendations are served from here, never from media_items.

# Every change to what is served, in order. The highest revision is the current one.
catalog_revisions = Table(
    "catalog_revisions", metadata,
    Column("revision", BigInteger, primary_key=True, autoincrement=False),
    Column("action", Text, nullable=False),
    # Why it was allowed, in the reviewer's words.
    Column("basis", Text, nullable=False),
    _now("created_at"),
    CheckConstraint("action IN ('create', 'approve', 'withdraw')", name="action"),
    CheckConstraint(r"basis ~ '\S'", name="basis"),
)

# One row per approved version of an item, served from from_revision until before to_revision.
catalog_entries = Table(
    "catalog_entries", metadata,
    Column("item_key", Text, ForeignKey("media_items.item_key"), nullable=False),
    Column("from_revision", BigInteger, ForeignKey("catalog_revisions.revision", name="fk_catalog_entries_from"),
           nullable=False),
    Column("to_revision", BigInteger, ForeignKey("catalog_revisions.revision", name="fk_catalog_entries_to")),
    # For filtering. `labels` holds themes, genres and tags as the recommendation module matches them.
    Column("domain", Text, nullable=False),
    Column("labels", ARRAY(Text), nullable=False),
    Column("episodes", Integer),
    Column("minutes", Integer),
    # Which texts the reviewer cleared for semantic use. What the record itself claims does not count.
    _labels("semantic_fields"),
    # SHA-256 of the text these fields make up. Vectors of any other text are not used. Null if there is no text.
    Column("semantic_hash", Text),
    # Whether the reviewer also allowed this text to be exported, which is another question than using it here.
    Column("semantic_export", Boolean, nullable=False, server_default=text("false")),
    # The media_items row and its typed relations, exactly as they were reviewed.
    Column("record", JSONB, nullable=False),
    PrimaryKeyConstraint("item_key", "from_revision"),
    CheckConstraint("to_revision > from_revision", name="to_revision"),
    CheckConstraint("semantic_hash IS NULL OR semantic_hash ~ '^[0-9a-f]{64}$' AND semantic_fields <> '{}'",
                    name="semantic_hash"),
    CheckConstraint("NOT semantic_export OR semantic_fields <> '{}'", name="semantic_export"),
    CheckConstraint("record @> jsonb_build_object('item_key', item_key, 'domain', domain, 'episodes', episodes, "
                    "'minutes', minutes)", name="record"),
    CheckConstraint("split_part(item_key, ':', 2) !~* '^movielens' AND NOT record ? 'research_only'", name="research"),
    Index("uq_catalog_entries_current", "item_key", unique=True, postgresql_where=text("to_revision IS NULL")),
    Index(None, "domain", "episodes", "minutes", postgresql_include=["item_key", "from_revision"],
          postgresql_where=text("to_revision IS NULL")),
    Index(None, "labels", postgresql_using="gin", postgresql_where=text("to_revision IS NULL")),
)

# Embeddings

# One row per vector space. Vectors are only comparable within one of them.
embedding_spaces = Table(
    "embedding_spaces", metadata,
    Column("embedding_model", Text, nullable=False),
    Column("model_version", Text, nullable=False),
    Column("embedding_dimension", Integer, nullable=False),
    _now("created_at"),
    PrimaryKeyConstraint("embedding_model", "model_version"),
    UniqueConstraint("embedding_model", "model_version", "embedding_dimension", name="uq_embedding_spaces_dimension"),
    CheckConstraint("embedding_dimension BETWEEN 1 AND 16000", name="embedding_dimension"),
)

media_embeddings = Table(
    "media_embeddings", metadata,
    Column("item_key", Text, ForeignKey("media_items.item_key", ondelete="CASCADE"), nullable=False),
    Column("embedding_model", Text, nullable=False),
    Column("model_version", Text, nullable=False),
    Column("embedding_dimension", Integer, nullable=False),
    # Of the text that the vector was computed from. Compare with catalog_entries.semantic_hash.
    Column("content_hash", Text, nullable=False),
    # No fixed dimension, because models differ. HNSW indexes are made for each space by app/db/embeddings.py.
    Column("embedding", Vector(), nullable=False),
    _now("created_at"),
    Column("domain", Text, Computed("split_part(item_key, ':', 1)", persisted=True), nullable=False),
    PrimaryKeyConstraint("item_key", "embedding_model", "model_version"),
    ForeignKeyConstraint(
        ["embedding_model", "model_version", "embedding_dimension"],
        ["embedding_spaces.embedding_model", "embedding_spaces.model_version",
         "embedding_spaces.embedding_dimension"]),
    CheckConstraint("vector_dims(embedding) = embedding_dimension", name="embedding_dimension"),
    CheckConstraint(f"split_part(item_key, ':', 2) !~* {RESEARCH}", name="research"),
    # Cosine similarity with a zero vector is undefined.
    CheckConstraint("vector_norm(embedding) > 0", name="embedding_norm"),
)
