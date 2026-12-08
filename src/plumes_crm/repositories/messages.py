import psycopg

from plumes_crm.db import Database


class MessageRepository:
  def __init__(self, database: Database):
    self.database = database

  def getExistingExternalIds(self, channel: str, conn: psycopg.Connection | None = None) -> set[str]:
    """Identifiants externes (ex. id Gmail) déjà stockés pour ce canal."""
    with self.database.use(conn) as c:
      rows = c.execute(
        "SELECT external_id FROM messages WHERE channel = %s AND external_id IS NOT NULL",
        (channel,),
      ).fetchall()
    return {row["external_id"] for row in rows}
