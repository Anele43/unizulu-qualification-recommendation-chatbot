"""
conftest.py
===========
Shared test setup. pytest loads this automatically for every test file.

WHY THE DATABASE FIXTURE IS `autouse`
-------------------------------------
The real database at db/unizulu.db holds learners' personal information
and their marks. A test suite that wrote to it would destroy real data and
would also be unreliable, because tests would see rows left behind by whoever
last used the system.

So `isolated_database` below is autouse: it applies to EVERY test in the suite
whether that test asks for it or not. Each test gets its own empty SQLite file
in a temporary folder, which pytest deletes afterwards. There is no way to
write a test that accidentally touches the real file, because opting in is not
something a test has to remember to do.

The patch works because db/database.py does
`from config import DATABASE_PATH`, which binds the value into that
module's own namespace - so replacing `db.database.DATABASE_PATH` is what
the connection function actually reads.
"""

import pytest

from db import database


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    """Give every test its own empty database file.

    monkeypatch undoes the change when the test finishes, so nothing leaks
    between tests even if one of them fails part way through.
    """
    test_database = tmp_path / "test-unizulu.db"
    monkeypatch.setattr(database, "DATABASE_PATH", test_database)

    database.init_database()

    yield test_database


@pytest.fixture(autouse=True)
def llm_off(monkeypatch):
    """Keep the language model out of the tests.

    Two reasons, and the second is the important one:

        1. A test suite that calls a paid API over the network is slow,
           costs money, and fails when the wifi does.
        2. A language model's wording is different every time. Asserting on
           it would make the tests flaky, and the FACTS are what these tests
           are checking - the facts come from our own code, which is exactly
           the separation the architecture is built on.

    Every test therefore exercises the template path, which is also the path
    the system uses with no API key. The LLM's own behaviour is checked
    separately in tests/test_llm_service.py, without calling the API.
    """
    from services import llm_service

    monkeypatch.setattr(llm_service, "LLM_ENABLED", False)

    yield


@pytest.fixture
def learner_token():
    """Register one grade 11 learner and return (learner, token).

    Used by the account and marks tests so each of them does not repeat the
    registration call.
    """
    from services import auth_service

    learner, token = auth_service.register(
        email="fixture@example.com",
        first_name="Sfundo",
        surname="Nxumalo",
        grade=11,
        password="Sfundo2026",
    )

    return learner, token


@pytest.fixture
def auth_header(learner_token):
    """The Authorization header for the fixture learner."""
    _, token = learner_token

    return {"Authorization": f"Bearer {token}"}
