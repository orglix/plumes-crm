import psycopg

from plumes_crm.db import Database


class ContactRepository:
  def __init__(self, database: Database):
    self.database = database

  def resolveOrCreateIdentity(
    self,
    channel: str,
    identifier: str,
    displayName: str | None = None,
    conn: psycopg.Connection | None = None,
  ) -> tuple[int, int]:
    """Retourne (contactId, identityId) pour cet identifiant, en créant contact + identité si besoin."""
    identifierNorm = identifier.strip().lower()

    with self.database.use(conn) as c:
      existing = c.execute(
        "SELECT id, contact_id FROM channels WHERE channel = %s AND identifier = %s",
        (channel, identifierNorm),
      ).fetchone()
      if existing:
        return existing["contact_id"], existing["id"]

      contactName = (displayName or "").strip() or identifierNorm.split("@")[0]
      contactId = c.execute(
        "INSERT INTO contacts (name, detected_status) VALUES (%s, 'active') RETURNING id",
        (contactName,),
      ).fetchone()["id"]

      identityId = c.execute(
        """
        INSERT INTO channels (contact_id, channel, identifier)
        VALUES (%s, %s, %s)
        ON CONFLICT (channel, identifier) DO UPDATE
            SET contact_id = channels.contact_id
        RETURNING id
        """,
        (contactId, channel, identifierNorm),
      ).fetchone()["id"]
      return contactId, identityId

  def touchLastInteraction(
    self,
    contactId: int,
    sentAt,
    conn: psycopg.Connection | None = None,
  ) -> None:
    """Fait avancer last_interaction_at du contact (jamais en arrière)."""
    with self.database.use(conn) as c:
      c.execute(
        """
        UPDATE contacts
        SET last_interaction_at = GREATEST(COALESCE(last_interaction_at, %s), %s)
        WHERE id = %s
        """,
        (sentAt, sentAt, contactId),
      )
