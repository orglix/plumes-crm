from datetime import datetime
from typing import Any

from plumes_crm.db import Database
from plumes_crm.repositories.threadSummaries import ThreadSummaryRepository


class Thread:
  def __init__(self, messages: list[dict[str, Any]]):
    # Sort first for computation of digest
    messages.sort(
      key=lambda m: (m.getSentAt() or datetime.max, int(m.getId()) or 0),
    )
    self.messages = messages

  def isUpdatable(self, last_id, contact_id, thread_key) -> tuple[bool, int | None]:
    # XXX both parameter can be retrieved from init if necessary ?
    target_id = int(last_id) if last_id is not None else None
    row = ThreadSummaryRepository(Database.fromEnv()).getSyncState(
      contact_id, thread_key, target_id
    )
    if not row:
      return True, None
    raw_sync_id = row["last_synced_message_id"]
    sync_id = int(raw_sync_id) if raw_sync_id is not None else None
    return bool(row["is_updatable"]), sync_id

  def getSummary(self, contact_id: int, thread_key: str) -> str | None:
    return ThreadSummaryRepository(Database.fromEnv()).getSummary(contact_id, thread_key)

  def getLastMessageAt(self, contact_id: int, thread_key: str):
    return ThreadSummaryRepository(Database.fromEnv()).getLastMessageAt(contact_id, thread_key)
