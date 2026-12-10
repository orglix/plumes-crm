from datetime import datetime, timezone

from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.messages import MessageRepository


def makeContactWithMessages(db, conn, count=2):
  """Crée un contact et `count` messages ; retourne (contactId, [ids des messages])."""
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", "r@example.invalid", "R", conn
  )
  messages = MessageRepository(db)
  messageIds = [
    messages.insert(
      contactId=contactId,
      identityId=identityId,
      channel="gmail",
      externalId=f"ext-r-{i}",
      threadId="thread-1",
      sender="r@example.invalid",
      recipient=None,
      subject="s",
      rawPayload={},
      cleanedContent="c",
      direction="inbound",
      sentAt=datetime(2026, 1, 2, tzinfo=timezone.utc),
      conn=conn,
    )
    for i in range(count)
  ]
  return contactId, messageIds
