from datetime import datetime, timezone

from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.followups import FollowupRepository


def at(day: int) -> datetime:
  return datetime(2026, 1, day, 12, tzinfo=timezone.utc)


def makeContact(db, conn) -> int:
  return ContactRepository(db).resolveOrCreateIdentity("gmail", "f@example.invalid", "F", conn)[0]


def row(conn, contactId):
  return conn.execute(
    "SELECT * FROM followup WHERE contact_id = %s AND thread_key = 't1'", (contactId,)
  ).fetchone()


def seed(db, conn, signature="a", day=1):
  contactId = makeContact(db, conn)
  FollowupRepository(db).upsertState(
    contactId=contactId, threadKey="t1", signature=signature, now=at(day), conn=conn
  )
  return contactId


def testFirstUpsertCreatesToCheck(db, conn):
  contactId = seed(db, conn)
  r = row(conn, contactId)
  assert r["status"] == "to_check"
  assert r["source_signature"] == "a"
  assert r["snoozed_until"] is None


def testSameSignatureKeepsPreviousDecision(db, conn):
  contactId = seed(db, conn)
  repo = FollowupRepository(db)
  repo.dismiss(contactId=contactId, threadKey="t1", now=at(2), conn=conn)
  repo.upsertState(contactId=contactId, threadKey="t1", signature="a", now=at(3), conn=conn)
  assert row(conn, contactId)["status"] == "dismissed"


def testChangedSignatureReopensAndClearsSnooze(db, conn):
  contactId = seed(db, conn)
  repo = FollowupRepository(db)
  repo.snooze(contactId=contactId, threadKey="t1", until=at(20), now=at(2), conn=conn)
  repo.upsertState(contactId=contactId, threadKey="t1", signature="b", now=at(3), conn=conn)
  r = row(conn, contactId)
  assert r["status"] == "to_check"
  assert r["snoozed_until"] is None
  assert r["source_signature"] == "b"


def testExpiredSnoozeReopens(db, conn):
  contactId = seed(db, conn)
  repo = FollowupRepository(db)
  repo.snooze(contactId=contactId, threadKey="t1", until=at(5), now=at(2), conn=conn)
  repo.upsertState(contactId=contactId, threadKey="t1", signature="a", now=at(6), conn=conn)
  assert row(conn, contactId)["status"] == "to_check"


def testActiveSnoozeStaysSnoozed(db, conn):
  contactId = seed(db, conn)
  repo = FollowupRepository(db)
  repo.snooze(contactId=contactId, threadKey="t1", until=at(20), now=at(2), conn=conn)
  repo.upsertState(contactId=contactId, threadKey="t1", signature="a", now=at(3), conn=conn)
  assert row(conn, contactId)["status"] == "snoozed"


def testSaveEvaluationStoresDecisionAndClearsSnooze(db, conn):
  contactId = seed(db, conn)
  FollowupRepository(db).saveEvaluation(
    contactId=contactId,
    threadKey="t1",
    status="to_follow_up",
    reason="devis sans réponse",
    suggestedAction="relancer",
    now=at(4),
    conn=conn,
  )
  r = row(conn, contactId)
  assert r["status"] == "to_follow_up"
  assert r["reason"] == "devis sans réponse"
  assert r["suggested_action"] == "relancer"
  assert r["evaluated_at"] == at(4)
  assert r["snoozed_until"] is None


def testDismissAndSnoozeRecordDecisionDate(db, conn):
  contactId = seed(db, conn)
  repo = FollowupRepository(db)
  repo.snooze(contactId=contactId, threadKey="t1", until=at(9), now=at(2), conn=conn)
  r = row(conn, contactId)
  assert (r["status"], r["snoozed_until"], r["decided_at"]) == ("snoozed", at(9), at(2))
  repo.dismiss(contactId=contactId, threadKey="t1", now=at(3), conn=conn)
  r = row(conn, contactId)
  assert (r["status"], r["snoozed_until"], r["decided_at"]) == ("dismissed", None, at(3))
