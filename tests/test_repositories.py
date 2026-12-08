from datetime import datetime, timezone

from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.messages import MessageRepository

D_OLD = datetime(2025, 1, 1, tzinfo=timezone.utc)
D_NEW = datetime(2026, 1, 2, tzinfo=timezone.utc)


def newMessage(contactId, identityId, externalId="ext-1", sentAt=D_NEW):
  return dict(
    contactId=contactId,
    identityId=identityId,
    channel="gmail",
    externalId=externalId,
    threadId="t1",
    sender="a@example.invalid",
    recipient=None,
    subject="Été",
    rawPayload={"k": "é"},
    cleanedContent="bonjour",
    direction="inbound",
    sentAt=sentAt,
  )


def testResolveCreatesThenFindsSameIdentity(db, conn):
  repo = ContactRepository(db)
  first = repo.resolveOrCreateIdentity("gmail", " Test@Example.Invalid ", "Test", conn)
  second = repo.resolveOrCreateIdentity("gmail", "test@example.invalid", None, conn)
  assert first == second


def testResolveUsesLocalPartWhenNoDisplayName(db, conn):
  repo = ContactRepository(db)
  contactId, _ = repo.resolveOrCreateIdentity("gmail", "jean.dupont@example.invalid", None, conn)
  row = conn.execute("SELECT name FROM contacts WHERE id = %s", (contactId,)).fetchone()
  assert row["name"] == "jean.dupont"


def testInsertReturnsIdThenNoneOnDuplicate(db, conn):
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", "a@example.invalid", "A", conn
  )
  messages = MessageRepository(db)
  first = messages.insert(**newMessage(contactId, identityId), conn=conn)
  second = messages.insert(**newMessage(contactId, identityId), conn=conn)
  assert isinstance(first, int)
  assert second is None


def testInsertStoresAccentsAndJson(db, conn):
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", "a@example.invalid", "A", conn
  )
  messageId = MessageRepository(db).insert(**newMessage(contactId, identityId), conn=conn)
  row = conn.execute("SELECT subject, raw_payload, recipient FROM messages WHERE id = %s", (messageId,)).fetchone()
  assert row["subject"] == "Été"
  assert row["raw_payload"] == {"k": "é"}
  assert row["recipient"] is None


def testExistingExternalIdsContainsInsertedMessage(db, conn):
  contactId, identityId = ContactRepository(db).resolveOrCreateIdentity(
    "gmail", "a@example.invalid", "A", conn
  )
  messages = MessageRepository(db)
  messages.insert(**newMessage(contactId, identityId, externalId="ext-known"), conn=conn)
  assert "ext-known" in messages.getExistingExternalIds("gmail", conn)


def testTouchLastInteractionNeverGoesBackwards(db, conn):
  contacts = ContactRepository(db)
  contactId, _ = contacts.resolveOrCreateIdentity("gmail", "a@example.invalid", "A", conn)
  contacts.touchLastInteraction(contactId, D_NEW, conn)
  contacts.touchLastInteraction(contactId, D_OLD, conn)
  row = conn.execute("SELECT last_interaction_at FROM contacts WHERE id = %s", (contactId,)).fetchone()
  assert row["last_interaction_at"] == D_NEW
