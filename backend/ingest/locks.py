"""PostgreSQL advisory locks, so that two imports never work at the same time.

They vanish with the database connection, so a crashed process leaves nothing
to clean up. SQLite (development, tests) has a single writer and needs none.
"""

from contextlib import contextmanager

from django.db import connection

SYNC_KEY = 7_204_001
LOAD_KEY = 7_204_002


@contextmanager
def sync_lock():
    """Yields True if this process may talk to Rahkaran, False if another one is."""
    if connection.vendor != "postgresql":
        yield True
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [SYNC_KEY])
        held = cursor.fetchone()[0]
    try:
        yield held
    finally:
        # After a lost connection the lock is gone already.
        if held and connection.is_usable():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [SYNC_KEY])


def wait_for_other_loads():
    """Inside a transaction: wait until no other import is writing."""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [LOAD_KEY])
