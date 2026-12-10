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

  def search(
    self, query: str, limit: int, conn: psycopg.Connection | None = None
  ) -> list[dict]:
    """Contacts dont le nom ou l'e-mail contient `query` (insensible à la casse)."""
    pattern = f"%{query.strip()}%"
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT id, email, name, created_at
        FROM contacts
        WHERE email ILIKE %s OR COALESCE(name, '') ILIKE %s
        ORDER BY id DESC
        LIMIT %s
        """,
        (pattern, pattern, limit),
      ).fetchall()

  def listInactive(
    self, minDays: int, limit: int, conn: psycopg.Connection | None = None
  ) -> list[dict]:
    """Contacts dont le dernier message date d'au moins minDays jours."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        WITH last_msg AS (
          SELECT DISTINCT ON (contact_id)
            contact_id,
            direction,
            subject,
            sent_at,
            LEFT(COALESCE(cleaned_content, ''), 400) AS snippet
          FROM messages
          WHERE contact_id IS NOT NULL
          ORDER BY contact_id, sent_at DESC NULLS LAST, id DESC
        )
        SELECT c.id, c.email, c.name, lm.direction, lm.subject, lm.sent_at, lm.snippet
        FROM contacts c
        JOIN last_msg lm ON lm.contact_id = c.id
        WHERE lm.sent_at < NOW() - (%s || ' days')::interval
        ORDER BY lm.sent_at ASC
        LIMIT %s
        """,
        (minDays, limit),
      ).fetchall()

  def listAll(self, conn: psycopg.Connection | None = None) -> list[dict]:
    """Tous les contacts, triés par nom puis e-mail."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT id, name, email, instagram_handle
        FROM contacts
        ORDER BY name ASC NULLS LAST, email ASC NULLS LAST, id ASC
        """
      ).fetchall()

  def listForDuplicateDetection(self, conn: psycopg.Connection | None = None) -> list[dict]:
    """Contacts non ignorés, avec leur nombre de messages et leurs identités (liste de dicts)."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
            c.id,
            c.name,
            c.last_interaction_at,
            COUNT(DISTINCT m.id) AS message_count,
            COALESCE(
                json_agg(
                    DISTINCT jsonb_build_object(
                        'id', ch.id,
                        'channel', ch.channel,
                        'identifier', ch.identifier
                    )
                ) FILTER (WHERE ch.id IS NOT NULL),
                '[]'::json
            ) AS channels
        FROM contacts c
        LEFT JOIN channels ch ON ch.contact_id = c.id
        LEFT JOIN messages m ON m.contact_id = c.id
        WHERE COALESCE(c.is_ignored, FALSE) = FALSE
        GROUP BY c.id
        ORDER BY c.last_interaction_at DESC NULLS LAST, c.id DESC
        """
      ).fetchall()

  def recalculateLastInteraction(
    self, contactId: int, conn: psycopg.Connection | None = None
  ) -> dict | None:
    """Remet last_interaction_at à la date du dernier message. Retourne {id, name} ou None."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        UPDATE contacts
        SET last_interaction_at = (
                SELECT MAX(sent_at) FROM messages WHERE contact_id = %s
            )
        WHERE id = %s
        RETURNING id, name
        """,
        (contactId, contactId),
      ).fetchone()

  def delete(self, contactId: int, conn: psycopg.Connection | None = None) -> None:
    with self.database.use(conn) as c:
      c.execute("DELETE FROM contacts WHERE id = %s", (contactId,))

  def listActiveIds(self, conn: psycopg.Connection | None = None) -> list[int]:
    """Identifiants des contacts non ignorés, dans l'ordre croissant."""
    with self.database.use(conn) as c:
      rows = c.execute(
        """
        SELECT id
        FROM contacts
        WHERE COALESCE(is_ignored, false) = false
        ORDER BY id ASC
        """
      ).fetchall()
    return [row["id"] for row in rows]
