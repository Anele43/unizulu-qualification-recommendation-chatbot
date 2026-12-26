"""
database.py
===========
Opens connections to the SQLite database and creates it on first use.

WHY A CONNECTION PER OPERATION, NOT ONE SHARED CONNECTION
---------------------------------------------------------
FastAPI runs ordinary (non-async) endpoint functions in a thread pool, so two
requests can be inside our code at the same moment on different threads. A
single sqlite3 connection shared between threads raises
"SQLite objects created in a thread can only be used in that same thread".

The fix people reach for first is `check_same_thread=False`, which silences
the error without making anything safe - it just moves the problem to
interleaved transactions. So instead every operation opens its own
connection through the `connect()` context manager below. Opening a SQLite
connection is a file handle, not a network round trip, so this costs
essentially nothing and removes the whole class of bug.

WHY RAW SQL AND NOT AN ORM
--------------------------
Every line of this project has to be defensible in a viva without notes. An
ORM hides the SQL that the documentation's ER diagram is supposed to
describe, and adds a layer of behaviour - lazy loading, session identity,
migrations - that would have to be explained before the actual design could
be. With the sqlite3 module the SQL in db/schema.sql and the SQL in
db/repository.py are the whole story.
"""

import sqlite3
from contextlib import contextmanager

from config import DATABASE_PATH, SCHEMA_PATH


@contextmanager
def connect():
    """Open a connection, commit on success, roll back on failure, always close.

    Used as:

        with connect() as connection:
            connection.execute("INSERT INTO ...", values)

    The commit happens when the block finishes without raising. If anything
    inside the block raises, the whole block is rolled back - so a half-saved
    report card is impossible rather than merely unlikely.
    """
    # The parent folder must exist before SQLite will create the file.
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)

    # Rows come back as objects you can index BY COLUMN NAME (row["email"])
    # instead of by position (row[1]). Position-based access silently returns
    # the wrong column the moment anyone adds a field to the table.
    connection.row_factory = sqlite3.Row

    # SQLite disables foreign keys by default, per connection, for backwards
    # compatibility with very old databases. Without this line every
    # ON DELETE CASCADE in schema.sql is ignored and deleting a learner would
    # leave their marks behind as orphans.
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_database() -> None:
    """Create every table, if it is not already there.

    Safe to call on every start-up: schema.sql uses CREATE TABLE IF NOT
    EXISTS throughout, so running it against an existing database changes
    nothing. That is what lets app.py call this at start-up and never
    think about it again.
    """
    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    with connect() as connection:
        # executescript runs a whole file of statements, unlike execute()
        # which takes exactly one.
        connection.executescript(schema)


def table_names() -> list[str]:
    """List the tables that exist. Used by /health and by the tests."""
    with connect() as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()

    return [row["name"] for row in rows]


def reset_database() -> None:
    """Delete every row from every table, keeping the structure.

    For tests and for clearing out demonstration data. Deliberately does NOT
    drop the file: a missing file and an empty one behave differently enough
    that tests should exercise the same shape the real system uses.
    """
    with connect() as connection:
        for name in ("chat_messages", "auth_sessions", "marks",
                     "learner_targets", "learners"):
            connection.execute(f"DELETE FROM {name}")


# ===========================================================================
# Quick check
# ===========================================================================

if __name__ == "__main__":
    init_database()

    print(f"database file: {DATABASE_PATH}")
    print(f"exists:        {DATABASE_PATH.exists()}")
    print("tables:")

    for name in table_names():
        with connect() as conn:
            columns = conn.execute(f"PRAGMA table_info({name})").fetchall()
        print(f"   {name:<18} {len(columns)} columns")
