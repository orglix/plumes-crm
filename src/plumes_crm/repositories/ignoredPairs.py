import psycopg

from plumes_crm.db import Database


class IgnoredPairRepository:
  def __init__(self, database: Database):
    self.database = database

  def listAll(self, conn: psycopg.Connection | None = None) -> set[tuple[int, int]]:
    with self.database.use(conn) as c:
      rows = c.execute("SELECT contact_id_a, contact_id_b FROM ignored_duplicate_pairs").fetchall()
    return {(r["contact_id_a"], r["contact_id_b"]) for r in rows}

  def add(self, id1: int, id2: int, conn: psycopg.Connection | None = None) -> None:
    """Enregistre la paire (plus petit id d'abord) ; sans effet si elle existe déjà."""
    a, b = min(id1, id2), max(id1, id2)
    with self.database.use(conn) as c:
      c.execute(
        """
        INSERT INTO ignored_duplicate_pairs (contact_id_a, contact_id_b)
        VALUES (%s, %s)
        ON CONFLICT (contact_id_a, contact_id_b) DO NOTHING
        """,
        (a, b),
      )

  def deleteInvolving(self, contactId: int, conn: psycopg.Connection | None = None) -> None:
    with self.database.use(conn) as c:
      c.execute(
        """
        DELETE FROM ignored_duplicate_pairs
        WHERE contact_id_a = %s OR contact_id_b = %s
        """,
        (contactId, contactId),
      )
