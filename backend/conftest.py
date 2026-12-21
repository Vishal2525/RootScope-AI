"""Test-only isolated dependencies. Never writes to the application's database."""
import os

# Test-only signing key. Never overrides a real environment variable.
os.environ.setdefault("ROOTSCOPE_DB_PASSWORD", "pytest-unused")
os.environ.setdefault("ROOTSCOPE_JWT_SECRET", "pytest-only-not-a-production-key-123456789")

import pytest
from test_day6_support import isolated_backend


@pytest.fixture
def backend(tmp_path):
    with isolated_backend(tmp_path) as env:
        yield env


@pytest.fixture
def secure_client(backend):
    return backend.client("engineer")
