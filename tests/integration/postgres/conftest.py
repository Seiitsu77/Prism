"""PostgreSQL tests. They need PRISM_TEST_DATABASE_URL and work in a database of their own."""
import os

import pytest
from sqlalchemy import text

from tests.api.conftest import Api, error_code, keys

SERVER = os.environ.get("PRISM_TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def server():
    if not SERVER:
        pytest.skip("PRISM_TEST_DATABASE_URL is not set")
    return SERVER


@pytest.fixture(scope="session")
def database(server):
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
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

    def boot(self, storage="postgres", **overrides):
        from app.config import Settings
        from app.main import create_app
        self.apps.append(create_app(Settings(
            engine="domains", catalog="postgres", storage=storage,
            database_url=self.url.render_as_string(hide_password=False)), **overrides))
        return self.apps[-1]

    def catalog(self, **options):
        from app.catalog.serving import PostgresCatalog
        return PostgresCatalog(self.engine, **options)

    def clean(self):
        for app in self.apps:
            app.state.database.dispose()
        for table in ("idempotency_records", "impressions", "interaction_events", "snapshot_items",
                      "recommendation_snapshots", "sessions", "catalog_entries"):
            self.sql(f"DELETE FROM {table}", purge=True)
        self.sql("DELETE FROM catalog_revisions WHERE revision > 0", purge=True)
        self.sql("DELETE FROM media_items")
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
