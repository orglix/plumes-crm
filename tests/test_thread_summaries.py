from datetime import datetime, timezone

from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.messages import MessageRepository
from plumes_crm.repositories.threadSummaries import ThreadSummaryRepository

D1 = datetime(2026, 1, 2, tzinfo=timezone.utc)
D2 = datetime(2026, 2, 3, tzinfo=timezone.utc)


def makeContactWithMessages(db, conn, count=2):
  """Crée un contact et `count` messages ; retourne (contactId, [ids des messages])."""
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", "t@example.invalid", "T", conn
  )
  messages = MessageRepository(db)
  messageIds = [
    messages.insert(
      contactId=contactId,
      identityId=identityId,
      channel="gmail",
      externalId=f"ext-{i}",
      threadId="thread-1",
      sender="t@example.invalid",
      recipient=None,
      subject="s",
      rawPayload={},
      cleanedContent="c",
      direction="inbound",
      sentAt=D1,
      conn=conn,
    )
    for i in range(count)
  ]
  return contactId, messageIds


def upsertArgs(contactId, lastSyncedMessageId, **overrides):
  args = dict(
    contactId=contactId,
    threadKey="thread-1",
    summary="premier résumé",
    categories=["prospect"],
    messageCount=2,
    lastMessageAt=D1,
    lastSyncedMessageId=lastSyncedMessageId,
    llmModel="test-model",
  )
  args.update(overrides)
  return args


def testReadsReturnNothingBeforeFirstUpsert(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  repo = ThreadSummaryRepository(db)
  assert repo.getSyncState(contactId, "thread-1", ids[0], conn) is None
  assert repo.getSummary(contactId, "thread-1", conn) is None
  assert repo.getLastMessageAt(contactId, "thread-1", conn) is None


def testUpsertThenReadBack(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  repo = ThreadSummaryRepository(db)
  repo.upsert(**upsertArgs(contactId, ids[0]), conn=conn)
  assert repo.getSummary(contactId, "thread-1", conn) == "premier résumé"
  assert repo.getLastMessageAt(contactId, "thread-1", conn) == D1


def testSyncStateTellsWhetherThreadIsUpdatable(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  repo = ThreadSummaryRepository(db)
  repo.upsert(**upsertArgs(contactId, ids[0]), conn=conn)
  same = repo.getSyncState(contactId, "thread-1", ids[0], conn)
  newer = repo.getSyncState(contactId, "thread-1", ids[1], conn)
  assert same["last_synced_message_id"] == ids[0] and same["is_updatable"] is False
  assert newer["is_updatable"] is True


def testSecondUpsertUpdatesInsteadOfDuplicating(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  repo = ThreadSummaryRepository(db)
  repo.upsert(**upsertArgs(contactId, ids[0]), conn=conn)
  created = conn.execute(
    "SELECT created_at FROM threads WHERE contact_id = %s", (contactId,)
  ).fetchone()["created_at"]
  repo.upsert(
    **upsertArgs(
      contactId, ids[1], summary="résumé mis à jour", messageCount=3, lastMessageAt=D2
    ),
    conn=conn,
  )
  rows = conn.execute("SELECT * FROM threads WHERE contact_id = %s", (contactId,)).fetchall()
  assert len(rows) == 1
  assert rows[0]["summary"] == "résumé mis à jour"
  assert rows[0]["message_count"] == 3
  assert rows[0]["last_synced_message_id"] == ids[1]
  assert rows[0]["created_at"] == created


def testUpsertReportsOneAffectedRow(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  repo = ThreadSummaryRepository(db)
  assert repo.upsert(**upsertArgs(contactId, ids[0]), conn=conn) == 1
  assert repo.upsert(**upsertArgs(contactId, ids[1]), conn=conn) == 1
