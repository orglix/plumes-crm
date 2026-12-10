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
