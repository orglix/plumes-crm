from datetime import datetime, timedelta, timezone

from plumes_crm.repositories.channels import ChannelRepository
from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.ignoredPairs import IgnoredPairRepository
from plumes_crm.repositories.messages import MessageRepository

NOW = datetime.now(timezone.utc)


def makeContact(db, conn, address, name):
  return ContactRepository(db).resolveOrCreateIdentity("gmail", address, name, conn)


def addMessage(db, conn, contactId, identityId, externalId, daysAgo):
  return MessageRepository(db).insert(
    contactId=contactId,
    identityId=identityId,
    channel="gmail",
    externalId=externalId,
    threadId="t",
    sender="x@example.invalid",
    recipient=None,
    subject="s",
    rawPayload={},
    cleanedContent="c",
    direction="inbound",
    sentAt=NOW - timedelta(days=daysAgo),
    conn=conn,
  )


def testChannelsListAndMoveAll(db, conn):
  master, _ = makeContact(db, conn, "m@example.invalid", "M")
  dup, _ = makeContact(db, conn, "d@example.invalid", "D")
  channels = ChannelRepository(db)
  assert channels.moveAll(dup, master, conn) == 1
  assert sorted(channels.listIdentifiers(master, conn)) == ["d@example.invalid", "m@example.invalid"]
  assert channels.listIdentifiers(dup, conn) == []


def testMessagesMoveAll(db, conn):
  master, _ = makeContact(db, conn, "m@example.invalid", "M")
  dup, dupIdentity = makeContact(db, conn, "d@example.invalid", "D")
  addMessage(db, conn, dup, dupIdentity, "ext-1", 2)
  addMessage(db, conn, dup, dupIdentity, "ext-2", 1)
  messages = MessageRepository(db)
  assert messages.moveAll(dup, master, conn) == 2
  assert len(messages.listForContacts([master], None, None, conn)) == 2
  assert messages.listForContacts([dup], None, None, conn) == []


def testIgnoredPairsAreStoredSortedAndDeletable(db, conn):
  a, _ = makeContact(db, conn, "a@example.invalid", "A")
  b, _ = makeContact(db, conn, "b@example.invalid", "B")
  pairs = IgnoredPairRepository(db)
  pairs.add(max(a, b), min(a, b), conn)
  pairs.add(a, b, conn)  # doublon : sans effet
  assert pairs.listAll(conn) == {(min(a, b), max(a, b))}
  pairs.deleteInvolving(a, conn)
  assert pairs.listAll(conn) == set()


def testRecalculateLastInteractionThenDelete(db, conn):
  contactId, identityId = makeContact(db, conn, "c@example.invalid", "C")
  addMessage(db, conn, contactId, identityId, "ext-old", 9)
  addMessage(db, conn, contactId, identityId, "ext-new", 2)
  contacts = ContactRepository(db)
  row = contacts.recalculateLastInteraction(contactId, conn)
  assert row == {"id": contactId, "name": "C"}
  newest = conn.execute("SELECT max(sent_at) AS m FROM messages WHERE contact_id = %s", (contactId,)).fetchone()
  stored = conn.execute("SELECT last_interaction_at AS l FROM contacts WHERE id = %s", (contactId,)).fetchone()
  assert stored["l"] == newest["m"]
  assert contacts.recalculateLastInteraction(0, conn) is None
  contacts.delete(contactId, conn)
  assert conn.execute("SELECT count(*) AS n FROM contacts WHERE id = %s", (contactId,)).fetchone()["n"] == 0


def testListForDuplicateDetectionCountsMessagesAndSkipsIgnored(db, conn):
  contactId, identityId = makeContact(db, conn, "c@example.invalid", "C")
  conn.execute(
    "INSERT INTO channels (contact_id, channel, identifier) VALUES (%s, 'instagram', 'c_insta')",
    (contactId,),
  )
  for i in range(3):
    addMessage(db, conn, contactId, identityId, f"ext-{i}", i + 1)
  hidden, _ = makeContact(db, conn, "h@example.invalid", "H")
  conn.execute("UPDATE contacts SET is_ignored = TRUE WHERE id = %s", (hidden,))
  rows = {r["id"]: r for r in ContactRepository(db).listForDuplicateDetection(conn)}
  assert hidden not in rows
  assert rows[contactId]["message_count"] == 3
  assert sorted(ch["identifier"] for ch in rows[contactId]["channels"]) == ["c@example.invalid", "c_insta"]
