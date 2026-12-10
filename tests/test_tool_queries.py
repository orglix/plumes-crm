from datetime import datetime, timedelta, timezone

from helpers import makeContactWithMessages

from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.followups import FollowupRepository
from plumes_crm.repositories.messages import MessageRepository
from plumes_crm.repositories.threadSummaries import ThreadSummaryRepository

NOW = datetime.now(timezone.utc)


def makeContact(db, conn, address, name):
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", address, name, conn
  )
  conn.execute("UPDATE contacts SET email = %s WHERE id = %s", (address, contactId))
  return contactId, identityId


def addMessage(db, conn, contactId, identityId, externalId, daysAgo, text="texte"):
  return MessageRepository(db).insert(
    contactId=contactId,
    identityId=identityId,
    channel="gmail",
    externalId=externalId,
    threadId="t1",
    sender="x@example.invalid",
    recipient=None,
    subject="s",
    rawPayload={},
    cleanedContent=text,
    direction="inbound",
    sentAt=NOW - timedelta(days=daysAgo),
    conn=conn,
  )


def addThread(db, conn, contactId, messageId, threadKey, daysAgo):
  ThreadSummaryRepository(db).upsert(
    contactId=contactId,
    threadKey=threadKey,
    summary="résumé",
    categories=["x"],
    messageCount=1,
    lastMessageAt=NOW - timedelta(days=daysAgo),
    lastSyncedMessageId=messageId,
    llmModel="m",
    conn=conn,
  )


def testSearchFindsByNameOrEmailIgnoringCase(db, conn):
  a, _ = makeContact(db, conn, "qzx.alpha@example.invalid", "Alpha Qzx")
  b, _ = makeContact(db, conn, "qzx.beta@example.invalid", "Beta Qzx")
  repo = ContactRepository(db)
  assert [r["id"] for r in repo.search("QZX.ALPHA", 10, conn)] == [a]
  assert [r["id"] for r in repo.search(" beta qzx ", 10, conn)] == [b]
  assert [r["id"] for r in repo.search("qzx", 10, conn)] == [b, a]
  assert [r["id"] for r in repo.search("qzx", 1, conn)] == [b]
  assert set(repo.search("qzx", 1, conn)[0]) == {"id", "email", "name", "created_at"}


def testListForContactsOrdersOldestFirstAndTruncates(db, conn):
  contactId, identityId = makeContact(db, conn, "m@example.invalid", "M")
  addMessage(db, conn, contactId, identityId, "ext-m-old", 5, "abcdefghij")
  addMessage(db, conn, contactId, identityId, "ext-m-new", 1, "klmnopqrst")
  repo = MessageRepository(db)
  rows = repo.listForContacts([contactId], None, None, conn)
  assert [r["content"] for r in rows] == ["abcdefghij", "klmnopqrst"]
  assert set(rows[0]) == {
    "id", "thread_id", "channel", "direction", "sender", "subject", "sent_at", "content"
  }
  assert [r["content"] for r in repo.listForContacts([contactId], 1, None, conn)] == ["abcdefghij"]
  assert [r["content"] for r in repo.listForContacts([contactId], None, 4, conn)] == ["abcd", "klmn"]


def testListInactiveUsesLastMessageOnly(db, conn):
  old, oldIdentity = makeContact(db, conn, "old@example.invalid", "Old")
  recent, recentIdentity = makeContact(db, conn, "recent@example.invalid", "Recent")
  addMessage(db, conn, old, oldIdentity, "ext-i-old", 30, "vieux")
  addMessage(db, conn, recent, recentIdentity, "ext-i-r1", 30, "ancien")
  addMessage(db, conn, recent, recentIdentity, "ext-i-r2", 1, "récent")
  rows = ContactRepository(db).listInactive(14, 1000, conn)
  ids = [r["id"] for r in rows]
  assert old in ids and recent not in ids
  assert [r["snippet"] for r in rows if r["id"] == old] == ["vieux"]


def testListForContactOrdersMostRecentThreadFirst(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-old", 10)
  addThread(db, conn, contactId, ids[1], "t-new", 2)
  rows = ThreadSummaryRepository(db).listForContact(contactId, conn)
  assert [r["thread_key"] for r in rows] == ["t-new", "t-old"]
  assert set(rows[0]) == {
    "id", "thread_key", "summary", "categories", "message_count", "last_message_at", "updated_at"
  }


def testDraftContextJoinsContactAndThread(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t1", 3)
  repo = FollowupRepository(db)
  repo.upsertState(contactId=contactId, threadKey="t1", signature="s", now=NOW, conn=conn)
  repo.saveEvaluation(contactId=contactId, threadKey="t1", status="to_follow_up",
                      reason="r1", suggestedAction="a1", now=NOW, conn=conn)
  row = repo.getDraftContext(contactId, "t1", conn)
  assert (row["reason"], row["suggested_action"], row["contact_name"], row["summary"]) == (
    "r1", "a1", "R", "résumé"
  )
  assert repo.getDraftContext(contactId, "inconnu", conn) is None


def testListAllOrdersByNameThenEmail(db, conn):
  last, _ = makeContact(db, conn, "zzz@example.invalid", "zzz-last-qzx")
  first, _ = makeContact(db, conn, "aaa@example.invalid", "aaa-first-qzx")
  rows = ContactRepository(db).listAll(conn)
  ids = [r["id"] for r in rows if r["id"] in (first, last)]
  assert ids == [first, last]
  assert set(rows[0]) == {"id", "name", "email", "instagram_handle"}


def testListActiveIdsSkipsIgnoredContactsAndIsAscending(db, conn):
  a, _ = makeContact(db, conn, "a@example.invalid", "A")
  b, _ = makeContact(db, conn, "b@example.invalid", "B")
  hidden, _ = makeContact(db, conn, "h@example.invalid", "H")
  conn.execute("UPDATE contacts SET is_ignored = TRUE WHERE id = %s", (hidden,))
  ids = ContactRepository(db).listActiveIds(conn)
  assert hidden not in ids
  assert [i for i in ids if i in (a, b)] == sorted((a, b))
