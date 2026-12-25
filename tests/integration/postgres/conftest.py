"""PostgreSQL tests. They need PRISM_TEST_DATABASE_URL and work in a database of their own."""
import os

import pytest
from sqlalchemy import text

from tests.api.conftest import Api, error_code, keys

SERVER = os.environ.get("PRISM_TEST_DATABASE_URL")
# Whatever these tests import is invented, also where it borrows the name of a real source.
INVENTED = ("demo", "synthetic", "test", "vec", "other", "wikidata", "bangumi", "x", "t", "s", "a", "foo", "malmo")


PERMIT = text("""
    INSERT INTO source_permissions (source, use, allowed, basis, decided_by)
    SELECT source, use, true, 'invented for these tests', 'project'
      FROM unnest(CAST(:sources AS text[])) source, unnest(ARRAY['store', 'display', 'embed', 'redistribute']) use""")


def permit(url):
    from app.db import make_engine
    engine = make_engine(url)
    with engine.begin() as db:
        db.execute(PERMIT, {"sources": list(INVENTED)})
    engine.dispose()


@pytest.fixture(scope="session")
def server():
    if not SERVER:
        pytest.skip("PRISM_TEST_DATABASE_URL is not set")
    return SERVER


@pytest.fixture(scope="session")
def database(server):
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
        permit(url)
        yield url


@pytest.fixture
def sql(database):
    """Runs one statement in its own transaction, outside the application."""
    from app.db import make_engine
    engine = make_engine(database)

    def run(statement, **values):
        with engine.begin() as db:
            result = db.execute(text(statement), values)
            return result.all() if result.returns_rows else result.rowcount

    yield run
    engine.dispose()


@pytest.fixture
def boot(database):
    """Starts another process, as far as the application can tell: only the database is shared."""
    from app.config import Settings
    from app.db import make_engine
    from app.main import create_app
    from app.storage.postgres import PostgreSQLSessionStore
    engines = []

    def start(**overrides):
        engines.append(make_engine(database))
        app = create_app(Settings(), store=PostgreSQLSessionStore(engines[-1]), **overrides)
        app.state.database = engines[-1]
        return app

    yield start
    for engine in engines:
        engine.dispose()


@pytest.fixture
def browser():
    """A browser, optionally continuing with the cookies and the page of an earlier one."""
    def open_(app, earlier=None):
        api = Api(app)
        if earlier:
            api.http.cookies.update(earlier.http.cookies)
            api.state, api._ids = earlier.state, earlier._ids
        return api
    return open_


@pytest.fixture
def movies(boot, browser):
    api = browser(boot())
    assert api.chat("想看心理博弈类电影，两小时以内").status_code == 200
    return api


@pytest.fixture
def session_id(sql):
    """Looks up a browser's row the way the server does: by the hash of its cookie."""
    import hashlib

    def find(api):
        token = api.http.cookies["prism_session"]
        return sql("SELECT id FROM sessions WHERE token_hash = :h",
                   h=hashlib.sha256(token.encode()).hexdigest())[0].id
    return find


@pytest.fixture(scope="module")
def catalogue_url(server):
    """A second database: tests that approve records must not change what others see."""
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
        permit(url)
        yield url


class Shop:
    """The operator's side of a catalogue, and the applications that serve it."""

    def __init__(self, url):
        from app.db import make_engine
        self.url, self.engine, self.apps = url, make_engine(url), []

    def load(self, *records, **options):
        import json

        from app.catalog.importer import import_records
        report = import_records(self.engine, [json.dumps(r) for r in records], strict=True, **options)
        assert report.written, report.rejected
        return report

    def publish(self, *records):
        report = self.load(*records, approve="invented for this test")
        assert report.approval.refused == ()
        return report.approval

    def sql(self, statement, purge=False, **values):
        with self.engine.begin() as db:
            if purge:
                db.exec_driver_sql("SET LOCAL prism.allow_purge = 'on'")
            result = db.execute(text(statement), values)
            return result.all() if result.returns_rows else result.rowcount

    def boot(self, storage="postgres", settings=(), **overrides):
        from app.config import Settings
        from app.main import create_app
        self.apps.append(create_app(Settings(
            engine="domains", catalog="postgres", storage=storage,
            database_url=self.url.render_as_string(hide_password=False), **dict(settings)), **overrides))
        return self.apps[-1]

    def catalog(self, **options):
        from app.catalog.serving import PostgresCatalog
        return PostgresCatalog(self.engine, **options)

    def clean(self):
        for app in self.apps:
            app.state.database.dispose()
        for table in ("idempotency_records", "impressions", "interaction_events", "searches", "snapshot_items",
                      "recommendation_snapshots", "sessions", "catalog_entries"):
            self.sql(f"DELETE FROM {table}", purge=True)
        self.sql("DELETE FROM catalog_revisions WHERE revision > 0", purge=True)
        self.sql("DELETE FROM media_items")  # And with them their names.
        self.sql("DELETE FROM title_revisions WHERE revision > 0", purge=True)
        with self.engine.begin() as db:  # A test may have changed what is permitted.
            db.exec_driver_sql("SET LOCAL prism.allow_purge = 'on'")
            db.exec_driver_sql("DELETE FROM source_permissions")
            db.execute(PERMIT, {"sources": list(INVENTED)})
        self.engine.dispose()


@pytest.fixture
def shop(catalogue_url):
    shop = Shop(catalogue_url)
    yield shop
    shop.clean()


@pytest.fixture
def helpers():
    class Helpers:
        keys = staticmethod(keys)
        error_code = staticmethod(error_code)
    return Helpers


class Library:
    """Approved items with vectors made up by hand. Distances are easy to see in three dimensions."""

    def __init__(self, shop):
        from app.db.embeddings import EmbeddingSpace
        self.shop, self.engine, self.space = shop, shop.engine, EmbeddingSpace("synthetic", "1", 3)

    def record(self, name, **changes):
        """"m1" is a movie and "a1" an anime."""
        domain, unit = {"m": ("movie", "minutes"), "a": ("anime", "episodes")}[name[0]]
        return {"schema_version": 1, "item_key": f"{domain}:synthetic:{name}", "title": f"片{name}", unit: 90,
                "provenance": {"snapshot": "fixture-1"}, **changes}

    def publish(self, *records, fields=("title", "tags"), **options):
        from app.catalog.approval import approve
        self.shop.load(*records)
        report = approve(self.engine, items=[r["item_key"] for r in records], basis="invented", semantic_fields=fields,
                         **options)
        assert report.refused == ()
        return report

    def line(self, record, vector, fields=("title", "tags"), space=None, **changes):
        """The hash is worked out from the record alone, not read from the database."""
        import json

        from app.synthetic import content_hash
        space = space or self.space
        return json.dumps({"schema_version": "1.0", "item_key": record["item_key"], "embedding_model": space.model,
                           "model_version": space.version, "dimension": space.dimension, "embedding": vector,
                           "content_hash": content_hash(record, fields), **changes})

    def embed(self, *pairs, space=None, **options):
        """Imports (record, vector) pairs, all of which have to be accepted."""
        from app.catalog.embeddings import import_embeddings
        space = space or self.space
        report = import_embeddings(self.engine, [self.line(*pair, space=space, **options) for pair in pairs], space)
        assert report.rejected == [], report.rejected
        return report

    def index(self, *spaces):
        from app.db.embeddings import build_index
        for space in spaces or (self.space,):
            for domain in ("movie", "anime"):
                build_index(self.engine, space, domain)

    def retrieval(self, engine=None, **options):
        from app.catalog.semantic import SemanticRetrieval
        return SemanticRetrieval(engine or self.engine, self.shop.catalog(**options))

    def stored(self):
        return self.shop.sql("SELECT item_key, model_version, content_hash, embedding::text, created_at "
                             "FROM media_embeddings ORDER BY item_key, model_version")

    def clean(self):
        for (name,) in self.shop.sql("SELECT indexname FROM pg_indexes WHERE indexname LIKE 'hnsw%'"):
            self.shop.sql(f"DROP INDEX {name}")
        # Not DELETE: as long as any older transaction could still see the deleted rows, the next test's
        # index contains them too, and may then find less than there is.
        self.shop.sql("TRUNCATE media_embeddings")
        self.shop.sql("DELETE FROM embedding_spaces")


@pytest.fixture
def library(shop):
    library = Library(shop)
    yield library
    library.clean()
