"""Independent local test harness, usable from pytest and unittest."""
import os
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from db_models import Organization, User
from auth_security import hash_password
from cache import get_cache
from rate_limit import get_rate_limiter
from main import create_app


class MemoryCache:
    def __init__(self):
        self.data = {}

    def get_or_load(self, key, loader, ttl=60):
        if key not in self.data:
            self.data[key] = loader()
        return self.data[key]

    def invalidate(self, key):
        self.data.pop(key, None)


@contextmanager
def isolated_backend(path):
    # PostgreSQL integration is opt-in and isolated by a random schema.
    # No app tables are dropped; default tests use a fresh SQLite database.
    url = os.getenv("ROOTSCOPE_TEST_DATABASE_URL")
    parent = None
    schema = "rootscope_test_" + uuid4().hex
    if url:
        parent = create_engine(url)
        with parent.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                               poolclass=StaticPool)
        @event.listens_for(engine, "connect")
        def sqlite_foreign_keys(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
    try:
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        password = "test-password-only"
        with factory.begin() as db:
            a = Organization(name="Org A", slug="org-a")
            b = Organization(name="Org B", slug="org-b")
            db.add_all([a, b])
            db.flush()
            org_ids = {"org-a": a.id, "org-b": b.id}
            hashed = hash_password(password)
            for role in ("admin", "engineer", "viewer"):
                for org in (a, b):
                    db.add(User(organization_id=org.id, role=role, password_hash=hashed,
                                email=f"{role}@example.test"))
        cache = MemoryCache()

        def override():
            with factory() as db:
                yield db

        def make_app(tool_reader=None):
            app = create_app(path, tool_reader)
            app.dependency_overrides[get_db] = override
            app.dependency_overrides[get_cache] = lambda: cache
            app.dependency_overrides[get_rate_limiter] = lambda: lambda *args: None
            return app

        app = make_app()

        def client(role=None, org="org-a", application=None):
            c = TestClient(application or app)
            if role:
                r = c.post("/auth/login", json={"organization_slug": org,
                           "email": f"{role}@example.test", "password": password})
                assert r.status_code == 200, r.text
                c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
            return c

        yield SimpleNamespace(app=app, make_app=make_app, client=client, factory=factory,
                              org_ids=org_ids, cache=cache)
    finally:
        engine.dispose()
        if parent is not None:
            with parent.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            parent.dispose()
