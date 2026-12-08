from datetime import datetime

from plumes_crm.db import Database


class ContactRepository:
  def __init__(self, db: Database):
    self.db = db

  def touchLastInteraction(self, contactId: int, at: datetime, conn=None) -> None:
    """Avance last_interaction_at, sans jamais la faire reculer."""
    with self.db.use(conn) as c:
      c.execute(
        """
        UPDATE contacts
        SET last_interaction_at = GREATEST(COALESCE(last_interaction_at, %s), %s)
        WHERE id = %s
        """,
        (at, at, contactId),
      )
