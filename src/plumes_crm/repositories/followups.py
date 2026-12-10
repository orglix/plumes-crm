from datetime import datetime

import psycopg

from plumes_crm.db import Database


class FollowupRepository:
  def __init__(self, database: Database):
    self.database = database

  def upsertState(
    self,
    *,
    contactId: int,
    threadKey: str,
    signature: str,
    now: datetime,
    conn: psycopg.Connection | None = None,
  ) -> None:
    """Crée la relance (to_check) ou la rouvre si la signature du thread a changé."""
    with self.database.use(conn) as c:
      c.execute(
        """
        INSERT INTO followup (
            contact_id, thread_key, status, source_signature, updated_at
        )
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (contact_id, thread_key) DO UPDATE SET
            status = CASE
                WHEN followup.source_signature IS DISTINCT FROM EXCLUDED.source_signature
                    THEN 'to_check'
                WHEN followup.status = 'snoozed'
                     AND followup.snoozed_until IS NOT NULL
                     AND followup.snoozed_until <= EXCLUDED.updated_at
                    THEN 'to_check'
                ELSE followup.status
            END,
            snoozed_until = CASE
                WHEN followup.source_signature IS DISTINCT FROM EXCLUDED.source_signature
                    THEN NULL
                ELSE followup.snoozed_until
            END,
            source_signature = EXCLUDED.source_signature,
            updated_at = EXCLUDED.updated_at
        """,
        (contactId, threadKey, "to_check", signature, now),
      )

  def saveEvaluation(
    self,
    *,
    contactId: int,
    threadKey: str,
    status: str,
    reason: str | None,
    suggestedAction: str | None,
    now: datetime,
    conn: psycopg.Connection | None = None,
  ) -> None:
    with self.database.use(conn) as c:
      c.execute(
        """
        UPDATE followup
        SET
            status = %s,
            reason = %s,
            suggested_action = %s,
            snoozed_until = NULL,
            evaluated_at = %s,
            updated_at = %s
        WHERE contact_id = %s
          AND thread_key = %s
        """,
        (status, reason, suggestedAction, now, now, contactId, threadKey),
      )

  def dismiss(
    self,
    *,
    contactId: int,
    threadKey: str,
    now: datetime,
    conn: psycopg.Connection | None = None,
  ) -> None:
    with self.database.use(conn) as c:
      c.execute(
        """
        UPDATE followup
        SET
            status = 'dismissed',
            snoozed_until = NULL,
            decided_at = %s,
            updated_at = %s
        WHERE contact_id = %s
          AND thread_key = %s
        """,
        (now, now, contactId, threadKey),
      )

  def snooze(
    self,
    *,
    contactId: int,
    threadKey: str,
    until: datetime,
    now: datetime,
    conn: psycopg.Connection | None = None,
  ) -> None:
    with self.database.use(conn) as c:
      c.execute(
        """
        UPDATE followup
        SET
            status = 'snoozed',
            snoozed_until = %s,
            decided_at = %s,
            updated_at = %s
        WHERE contact_id = %s
          AND thread_key = %s
        """,
        (until, now, now, contactId, threadKey),
      )

  def listToCheck(self, conn: psycopg.Connection | None = None) -> list[dict]:
    """Relances à évaluer (to_check), avec le résumé de leur thread."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
            f.id AS followup_id,
            f.contact_id,
            f.thread_key,
            f.source_signature,
            t.summary,
            t.categories,
            t.message_count,
            t.last_message_at,
            t.updated_at
        FROM followup f
        JOIN threads t
          ON t.contact_id = f.contact_id
         AND t.thread_key = f.thread_key
        WHERE f.status = 'to_check'
        ORDER BY t.last_message_at DESC NULLS LAST, f.id ASC
        """
      ).fetchall()

  def countToFollowUp(self, conn: psycopg.Connection | None = None) -> int:
    with self.database.use(conn) as c:
      row = c.execute(
        "SELECT COUNT(*) AS cnt FROM followup WHERE status = 'to_follow_up'"
      ).fetchone()
    return row["cnt"] if row else 0

  def listToFollowUp(self, conn: psycopg.Connection | None = None) -> list[dict]:
    """Relances à faire (to_follow_up), avec le contact et, s'il existe, le résumé du thread."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
            f.id,
            f.contact_id,
            f.thread_key,
            f.status,
            f.reason,
            f.suggested_action,
            f.evaluated_at,
            c.name AS contact_name,
            c.email AS contact_email,
            c.instagram_handle AS contact_instagram,
            t.categories,
            t.last_message_at,
            t.summary
        FROM followup f
        JOIN contacts c
          ON c.id = f.contact_id
        LEFT JOIN threads t
          ON t.contact_id = f.contact_id
         AND t.thread_key = f.thread_key
        WHERE f.status = 'to_follow_up'
        ORDER BY t.last_message_at ASC NULLS LAST, f.id ASC
        """
      ).fetchall()

  def getDraftContext(
    self, contactId: int, threadKey: str, conn: psycopg.Connection | None = None
  ) -> dict | None:
    """Raison, piste suggérée, contact et résumé du thread pour rédiger un brouillon de relance."""
    with self.database.use(conn) as c:
      return c.execute(
        """
        SELECT
            f.reason,
            f.suggested_action,
            c.name AS contact_name,
            c.email AS contact_email,
            t.summary
        FROM followup f
        JOIN contacts c ON c.id = f.contact_id
        LEFT JOIN threads t
          ON t.contact_id = f.contact_id
         AND t.thread_key = f.thread_key
        WHERE f.contact_id = %s AND f.thread_key = %s
        """,
        (contactId, threadKey),
      ).fetchone()
