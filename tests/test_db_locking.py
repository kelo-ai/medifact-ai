"""A Streamlit run interrupted mid-write (rerun/stop are BaseExceptions) must not leave the DB locked."""
import threading

import pytest

from medifact.db import connection
from medifact.db import repositories as repo


class FakeRerun(BaseException):
    """Stands in for Streamlit's RerunException / StopException."""


def _interrupted_run(user_id: int) -> None:
    with connection.run_scope():
        c = connection.get_conn()
        c.execute("UPDATE users SET full_name = 'half-written' WHERE id = ?", (user_id,))  # opens a write txn
        raise FakeRerun()  # user clicked again before commit


def test_interrupted_run_does_not_lock_database(conn, user_id):
    t = threading.Thread(target=lambda: pytest.raises(FakeRerun, _interrupted_run, user_id))
    t.start()
    t.join()
    other = connection.connect()
    other.execute("PRAGMA busy_timeout=500")
    repo.record_login_success(other, user_id)  # would raise "database is locked" before the fix
    assert other.execute("SELECT full_name FROM users WHERE id=?", (user_id,)).fetchone()[0] != "half-written"
    other.close()


def test_run_scope_closes_connection_per_run(conn):
    before = len(connection._all)
    for _ in range(5):
        def run():
            with connection.run_scope():
                connection.get_conn().execute("SELECT 1")
        t = threading.Thread(target=run)
        t.start()
        t.join()
    assert len(connection._all) == before  # no connection leaked per Streamlit run
