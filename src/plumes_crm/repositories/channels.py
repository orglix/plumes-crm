import psycopg

from plumes_crm.db import Database


class ChannelRepository:
  def __init__(self, database: Database):
    self.database = database

  def listIdentifiers(
    self, contactId: int, conn: psycopg.Connection | None = None
  ) -> list[str | None]:
    with self.database.use(conn) as c:
      rows = c.execute(
        "SELECT identifier FROM channels WHERE contact_id = %s", (contactId,)
      ).fetchall()
    return [r["identifier"] for r in rows]

  def moveAll(
    self, fromContactId: int, toContactId: int, conn: psycopg.Connection | None = None
  ) -> int:
    """Rattache toutes les identités de fromContactId à toContactId. Retourne leur nombre."""
    with self.database.use(conn) as c:
      cur = c.execute(
        "UPDATE channels SET contact_id = %s WHERE contact_id = %s",
        (toContactId, fromContactId),
      )
      return cur.rowcount
