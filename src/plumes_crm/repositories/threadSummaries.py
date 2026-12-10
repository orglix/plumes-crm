from datetime import datetime

import psycopg

from plumes_crm.db import Database


class ThreadSummaryRepository:
  def __init__(self, database: Database):
    self.database = database

  def getSyncState(
    self, contactId: int, threadKey: str, targetId: int | None, conn: psycopg.Connection | None = None
  ) -> dict | None:
    """last_synced_message_id et is_updatable (différent de targetId), ou None si pas de résumé."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
          last_synced_message_id,
          (last_synced_message_id IS DISTINCT FROM %s) AS is_updatable
        FROM threads
        WHERE contact_id = %s AND thread_key = %s
        """,
        (targetId, contactId, threadKey),
      ).fetchone()

  def getSummary(
    self, contactId: int, threadKey: str, conn: psycopg.Connection | None = None
  ) -> str | None:
    with self.database.use(conn) as c:
      row = c.execute(
        "SELECT summary FROM threads WHERE contact_id = %s AND thread_key = %s",
        (contactId, threadKey),
      ).fetchone()
    return row["summary"] if row else None

  def getLastMessageAt(
    self, contactId: int, threadKey: str, conn: psycopg.Connection | None = None
  ) -> datetime | None:
    with self.database.use(conn) as c:
      row = c.execute(
        "SELECT last_message_at FROM threads WHERE contact_id = %s AND thread_key = %s",
        (contactId, threadKey),
      ).fetchone()
    return row["last_message_at"] if row else None

  def upsert(
    self,
    *,
    contactId: int,
    threadKey: str,
    summary: str,
    categories: list[str],
    messageCount: int,
    lastMessageAt: datetime,
    lastSyncedMessageId: int,
    llmModel: str,
    conn: psycopg.Connection | None = None,
  ) -> int:
    """Retourne le nombre de lignes touchées (1 attendu)."""
    with self.database.use(conn) as c:
      cur = c.execute(
        """
        INSERT INTO threads (
            contact_id, thread_key, summary, categories, message_count,
            last_message_at, created_at, updated_at, last_synced_message_id, llm_model
        )
        VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, %s, %s)
        ON CONFLICT (contact_id, thread_key) DO UPDATE SET
            summary = EXCLUDED.summary,
            categories = EXCLUDED.categories,
            last_synced_message_id = EXCLUDED.last_synced_message_id,
            llm_model = EXCLUDED.llm_model,
            message_count = EXCLUDED.message_count,
            last_message_at = EXCLUDED.last_message_at,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
          contactId,
          threadKey,
          summary,
          categories,
          messageCount,
          lastMessageAt,
          lastSyncedMessageId,
          llmModel,
        ),
      )
      return cur.rowcount

  def getLatestPerContact(
    self, maxAgeDays: int, conn: psycopg.Connection | None = None
  ) -> list[dict]:
    """Le thread résumé le plus récent de chaque contact, sur les maxAgeDays derniers jours."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT DISTINCT ON (contact_id)
            id,
            contact_id,
            thread_key,
            summary,
            categories,
            message_count,
            last_message_at,
            last_synced_message_id,
            updated_at
        FROM threads
        WHERE summary IS NOT NULL
          AND btrim(summary) <> ''
          AND COALESCE(last_message_at, updated_at, created_at) >= (NOW() AT TIME ZONE 'utc') - (%s * INTERVAL '1 day')
        ORDER BY
            contact_id,
            COALESCE(last_message_at, updated_at, created_at) DESC,
            id DESC
        """,
        (maxAgeDays,),
      ).fetchall()

  def listForContact(
    self, contactId: int, conn: psycopg.Connection | None = None
  ) -> list[dict]:
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
            id,
            thread_key,
            summary,
            categories,
            message_count,
            last_message_at,
            updated_at
        FROM threads
        WHERE contact_id = %s
        ORDER BY last_message_at DESC NULLS LAST, id DESC
        """,
        (contactId,),
      ).fetchall()
