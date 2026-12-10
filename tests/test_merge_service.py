from datetime import datetime, timedelta, timezone

import pytest

from plumes_crm.merge_service import (
  find_duplicate_candidates,
  ignore_duplicate_pair,
  merge_contacts,
)
from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.followups import FollowupRepository
from plumes_crm.repositories.messages import MessageRepository
from plumes_crm.repositories.threadSummaries import ThreadSummaryRepository

NOW = datetime.now(timezone.utc)


def makeContact(database, address, name, messageDays=()):
  """Crée (et valide) un contact avec une identité Gmail et un message par valeur de messageDays."""
  with database.open() as conn:
    contactId, identityId = ContactRepository(database).resolveOrCreateIdentity(
      "gmail", address, name, conn
    )
    for i, days in enumerate(messageDays):
      MessageRepository(database).insert(
        contactId=contactId,
        identityId=identityId,
        channel="gmail",
        externalId=f"{address}-{i}",
        threadId="t",
        sender=address,
        recipient=None,
        subject="s",
        rawPayload={},
        cleanedContent="c",
        direction="inbound",
        sentAt=NOW - timedelta(days=days),
        conn=conn,
      )
  return contactId


def rows(database, sql, params=()):
  with database.open() as conn:
    return conn.execute(sql, params).fetchall()


def testMergeMovesChannelsAndMessagesAndDeletesDuplicate(committedDb):
  master = makeContact(committedDb, "m@example.invalid", "Master", [5])
  dup = makeContact(committedDb, "d@example.invalid", "Dup", [2, 1])

  result = merge_contacts(master, dup)

  assert result["deleted_id"] == dup
  assert result["merged_into"]["id"] == master and result["merged_into"]["name"] == "Master"
  channels = rows(committedDb, "SELECT contact_id, identifier FROM channels ORDER BY identifier")
  assert [(r["contact_id"], r["identifier"]) for r in channels] == [
    (master, "d@example.invalid"),
    (master, "m@example.invalid"),
  ]
  assert rows(committedDb, "SELECT count(*) AS n FROM messages WHERE contact_id = %s", (master,))[0]["n"] == 3
  assert rows(committedDb, "SELECT count(*) AS n FROM contacts WHERE id = %s", (dup,))[0]["n"] == 0
  last = rows(committedDb, "SELECT last_interaction_at FROM contacts WHERE id = %s", (master,))[0]
  newest = rows(committedDb, "SELECT max(sent_at) AS m FROM messages")[0]
  assert last["last_interaction_at"] == newest["m"]


def testMergeRefusesSystemAddressAndChangesNothing(committedDb):
  master = makeContact(committedDb, "m@example.invalid", "Master", [5])
  system = makeContact(committedDb, "wordpress@plumes-creatives.fr", "WP", [1])
  with pytest.raises(ValueError, match="adresse système"):
    merge_contacts(master, system)
  assert rows(committedDb, "SELECT count(*) AS n FROM contacts")[0]["n"] == 2
  assert rows(committedDb, "SELECT count(*) AS n FROM messages WHERE contact_id = %s", (system,))[0]["n"] == 1


def testMergeRefusesMergingContactWithItself(committedDb):
  contact = makeContact(committedDb, "m@example.invalid", "Master", [5])
  with pytest.raises(ValueError, match="lui-même"):
    merge_contacts(contact, contact)


def testMergeForgetsIgnoredPairsOfTheDuplicateOnly(committedDb):
  master = makeContact(committedDb, "m@example.invalid", "Master")
  dup = makeContact(committedDb, "d@example.invalid", "Dup")
  other = makeContact(committedDb, "o@example.invalid", "Other")
  ignore_duplicate_pair(dup, other)
  ignore_duplicate_pair(other, master)

  merge_contacts(master, dup)

  pairs = rows(committedDb, "SELECT contact_id_a, contact_id_b FROM ignored_duplicate_pairs")
  assert [(r["contact_id_a"], r["contact_id_b"]) for r in pairs] == [(min(master, other), max(master, other))]


def testDuplicatesFoundBySameNameOrCloseIdentifier(committedDb):
  a1 = makeContact(committedDb, "jean.dupont@example.invalid", "Jean Dupont", [1, 2])
  a2 = makeContact(committedDb, "jdupont@other.invalid", "Dupont Jean", [3])
  b1 = makeContact(committedDb, "marie.curie@example.invalid", "Marie Curie")
  b2 = makeContact(committedDb, "mariecurie@other.invalid", "M. C.")

  candidates = find_duplicate_candidates()
  byPair = {frozenset((c["master"]["id"], c["duplicate"]["id"])): c for c in candidates}

  assert len(candidates) == 2
  nameMatch = byPair[frozenset((a1, a2))]
  assert nameMatch["reasons"] == ["Nom identique / inversé"]
  assert nameMatch["master"]["id"] == a1  # le plus de messages devient le maître
  assert byPair[frozenset((b1, b2))]["reasons"][0].startswith("Identifiant proche")


def testDuplicatesSkipSystemAddressesAndIgnoredPairs(committedDb):
  makeContact(committedDb, "wordpress@plumes-creatives.fr", "Jean Dupont")
  makeContact(committedDb, "x@example.invalid", "Dupont Jean")
  p1 = makeContact(committedDb, "p1@example.invalid", "Anne Martin")
  p2 = makeContact(committedDb, "p2@example.invalid", "Martin Anne")
  ignore_duplicate_pair(p2, p1)
  assert find_duplicate_candidates() == []


def testDuplicatesRespectLimit(committedDb):
  for i in range(3):
    makeContact(committedDb, f"same{i}@example.invalid", "Paul Durand")
  assert len(find_duplicate_candidates(limit=2)) == 2


def testMergeDropsDuplicateThreadsAndFollowupsBecauseOfCascade(committedDb):
  """Comportement ACTUEL, à revoir : résumés et relances du doublon sont supprimés (ON DELETE CASCADE)."""
  master = makeContact(committedDb, "m@example.invalid", "Master", [5])
  dup = makeContact(committedDb, "d@example.invalid", "Dup", [2])
  dupMessageId = rows(committedDb, "SELECT id FROM messages WHERE contact_id = %s", (dup,))[0]["id"]
  with committedDb.open() as conn:
    ThreadSummaryRepository(committedDb).upsert(
      contactId=dup, threadKey="t", summary="s", categories=["x"], messageCount=1,
      lastMessageAt=NOW, lastSyncedMessageId=dupMessageId, llmModel="m", conn=conn,
    )
    FollowupRepository(committedDb).upsertState(
      contactId=dup, threadKey="t", signature="s", now=NOW, conn=conn
    )

  merge_contacts(master, dup)

  assert rows(committedDb, "SELECT count(*) AS n FROM threads")[0]["n"] == 0
  assert rows(committedDb, "SELECT count(*) AS n FROM followup")[0]["n"] == 0
