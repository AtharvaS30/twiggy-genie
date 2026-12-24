import os

os.environ["DATABASE_URL"] = "sqlite:///test.db"  # never touch the real database

import pytest


@pytest.fixture(scope="session")
def live():
    """One started app for all tests: the MCP session manager can only start once."""
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        yield client
