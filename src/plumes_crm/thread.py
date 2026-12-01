from datetime import datetime
from plumes_crm.database import get_db_connection
from typing import Any

class Thread:
  def __init__(self, messages: list[dict[str, Any]]):
    # Sort first for computation of digest
    messages.sort(
      key=lambda m: (
        m.getSentAt() or datetime.max,
        int(m.getId()) or 0),
    )
    self.messages = messages


  def isUpdatable(self, last_id, contact_id, thread_key) -> bool:
    # XXX both parameter can be retrieved from init if necessary ?
    target_id = int(last_id) if last_id is not None else None
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          """
          SELECT
            last_synced_message_id,
            (last_synced_message_id IS DISTINCT FROM %s) AS is_updatable
          FROM threads
          WHERE contact_id = %s AND thread_key = %s
          """,
          (target_id, contact_id, thread_key),
        )
        row = cur.fetchone()

    if not row:
      return True, None

    if isinstance(row, dict):
      raw_sync_id = row.get("last_synced_message_id")
      updatable = bool(row.get("is_updatable"))
    else:
      raw_sync_id = row[0]
      updatable = bool(row[1])

    sync_id = int(raw_sync_id) if raw_sync_id is not None else None
    return updatable, sync_id

  def getSummary(self, contact_id: int, thread_key: str) -> str | None:
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          """
          SELECT summary
          FROM threads
          WHERE contact_id = %s AND thread_key = %s
          """,
          (contact_id, thread_key),
        )
        row = cur.fetchone()

    if not row:
      return None
    return row.get("summary") if isinstance(row, dict) else row[0]

  def getLastMessageAt(self, contact_id: int, thread_key: str):
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          """
          SELECT last_message_at
          FROM threads
          WHERE contact_id = %s AND thread_key = %s
          """,
          (contact_id, thread_key),
        )
        row = cur.fetchone()

    if not row:
      return None
    return row.get("last_message_at") if isinstance(row, dict) else row[0]
