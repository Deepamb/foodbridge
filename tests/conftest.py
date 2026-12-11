import os

import pytest
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()

_test_url = os.getenv("TEST_DATABASE_URL")
_main_url = os.getenv("DATABASE_URL")

# Safety checks: these tests wipe every table, so they must never touch the real database.
if not _test_url:
    pytest.exit("TEST_DATABASE_URL is not set in .env", returncode=1)
if _test_url == _main_url:
    pytest.exit("TEST_DATABASE_URL must be different from DATABASE_URL", returncode=1)
if "test" not in (make_url(_test_url).database or "").lower():
    pytest.exit("The test database name must contain the word 'test'", returncode=1)

# Point the app at the test database before the app is imported.
os.environ["DATABASE_URL"] = _test_url


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app import models  # noqa: F401
    from app.database import Base, engine
    from app.main import app

    Base.metadata.drop_all(bind=engine)    # start every test from empty tables
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c