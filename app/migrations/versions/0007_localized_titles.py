"""The names of films in simplified Chinese (mainland China) and in English, only for showing them.

The SQL is frozen on purpose: later changes to app/db/tables.py need their own migration.
"""
from alembic import context, op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

# A table of its own, so a service that does not know it goes on as before.
TABLE = r"""
CREATE TABLE localized_titles (
    item_key TEXT NOT NULL,
    source TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    title_zh_cn TEXT,
    title_en TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_localized_titles PRIMARY KEY (item_key),
    CONSTRAINT fk_localized_titles_media_items FOREIGN KEY(item_key) REFERENCES media_items (item_key) ON DELETE CASCADE,
    CONSTRAINT ck_localized_titles_source CHECK (source ~ '^[a-z0-9_-]+$'),
    CONSTRAINT ck_localized_titles_snapshot CHECK (snapshot ~ '\S'),
    CONSTRAINT ck_localized_titles_title_zh_cn CHECK (title_zh_cn ~ '\S' AND char_length(title_zh_cn) <= 300),
    CONSTRAINT ck_localized_titles_title_en CHECK (title_en ~ '\S' AND char_length(title_en) <= 300),
    CONSTRAINT ck_localized_titles_research CHECK (source !~* '^(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[_-]?compass)')
)
"""


def upgrade() -> None:
    op.execute(TABLE)


def downgrade() -> None:
    """Drops the names, also those that somebody corrected by hand. So it refuses if there are any."""
    allowed = context.get_x_argument(as_dictionary=True).get("drop_data") == "yes"
    if not allowed and op.get_bind().exec_driver_sql("SELECT EXISTS (SELECT FROM localized_titles)").scalar():
        raise RuntimeError("localized_titles is not empty. Back up the database, then add -x drop_data=yes.")
    op.execute("DROP TABLE localized_titles")
