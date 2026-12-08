import json
from datetime import datetime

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

  def insert(
    self,
    *,
    contactId: int,
    identityId: int,
    channel: str,
    externalId: str,
    threadId: str | None,
    sender: str,
    recipient: str | None,
    subject: str | None,
    rawPayload: dict,
    cleanedContent: str,
    direction: str,
    sentAt: datetime,
    conn: psycopg.Connection | None = None,
  ) -> int | None:
    """Insère un message. Retourne son id, ou None s'il existait déjà (même external_id)."""
    with self.database.use(conn) as c:
      row = c.execute(
        """
        INSERT INTO messages (
            contact_id, identity_id, external_id, thread_id, channel,
            sender, recipient, subject, raw_payload, cleaned_content,
            direction, sent_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
        ON CONFLICT (external_id) DO NOTHING
        RETURNING id
        """,
        (
          contactId,
          identityId,
          externalId,
          threadId,
          channel,
          sender,
          recipient,
          subject,
          json.dumps(rawPayload, ensure_ascii=False),
          cleanedContent,
          direction,
          sentAt,
        ),
      ).fetchone()
    return row["id"] if row else None
