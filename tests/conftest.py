import os

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from plumes_crm.db import Database


@pytest.fixture(scope="session")
def testDsn() -> str:
  dsn = os.environ.get("TEST_DATABASE_URL")
  if not dsn:
    pytest.skip("TEST_DATABASE_URL absente (lancer avec --env-file .env.test)")
  dbName = conninfo_to_dict(dsn).get("dbname", "")
  if not dbName.endswith("_test"):
    pytest.exit(f"REFUS : la base '{dbName}' ne finit pas par _test", returncode=2)
  return dsn


@pytest.fixture
def db(testDsn: str) -> Database:
  return Database(testDsn)


@pytest.fixture
def conn(db: Database):
  """Connexion de test : tout est annulé à la fin du test."""
  with db.open() as connection:
    yield connection
    connection.rollback()


@pytest.fixture
def committedDb(testDsn: str, monkeypatch):
  """Base de test où le code testé peut committer (il utilise DATABASE_URL) ; vidée avant et après."""
  monkeypatch.setenv("DATABASE_URL", testDsn)
  database = Database(testDsn)

  def wipe():
    with database.open() as c:
      name = c.execute("SELECT current_database() AS n").fetchone()["n"]
      assert name.endswith("_test"), f"REFUS de vider la base {name}"
      c.execute(
        "TRUNCATE messages, channels, threads, followup, ignored_duplicate_pairs, contacts "
        "RESTART IDENTITY CASCADE"
      )

  wipe()
  yield database
  wipe()
