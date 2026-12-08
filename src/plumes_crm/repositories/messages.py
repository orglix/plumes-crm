import json
from datetime import datetime
from typing import Any

from plumes_crm.db import Database


class MessageRepository:
  def __init__(self, db: Database):
    self.db = db

  def getExistingExternalIds(self, channel: str = "gmail") -> set[str]:
    with self.db.use() as conn:
      rows = conn.execute(
        "SELECT external_id FROM messages WHERE channel = %s", (channel,)
      ).fetchall()
    return {row["external_id"] for row in rows}

  def insert(
    self,
    *,
    contactId: int | None,
    identityId: int | None,
    externalId: str,
    threadId: str | None,
    channel: str,
    sender: str,
    recipient: str | None,
    subject: str | None,
    rawPayload: Any,
    cleanedContent: str | None,
    direction: str,
    sentAt: datetime | None,
    conn=None,
  ) -> int | None:
    """Insère un message. Retourne son id, ou None s'il existait déjà (external_id unique)."""
    with self.db.use(conn) as c:
      row = c.execute(
        """
        INSERT INTO messages (
          contact_id, identity_id, external_id, thread_id, channel,
          sender, recipient, subject, raw_payload, cleaned_content, direction, sent_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
        ON CONFLICT (external_id) DO NOTHING
        RETURNING id
        """,
        (
          contactId, identityId, externalId, threadId, channel,
          sender, recipient, subject, json.dumps(rawPayload, ensure_ascii=False),
          cleanedContent, direction, sentAt,
        ),
      ).fetchone()
    return row["id"] if row else None

  def getToClean(self, channel: str = "gmail", limit: int | None = None) -> list[dict]:
    """Messages dont cleaned_content est encore NULL (les plus anciens d'abord)."""
    query = """
      SELECT id, external_id, subject, raw_payload
      FROM messages
      WHERE channel = %s AND cleaned_content IS NULL
      ORDER BY id ASC
    """
    params: list = [channel]
    if limit is not None:
      query += " LIMIT %s"
      params.append(limit)
    with self.db.use() as conn:
      return conn.execute(query, params).fetchall()

  def updateCleanedContent(self, messageId: int, cleanedContent: str, conn=None) -> None:
    with self.db.use(conn) as c:
      c.execute(
        "UPDATE messages SET cleaned_content = %s WHERE id = %s",
        (cleanedContent, messageId),
      )
