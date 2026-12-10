from datetime import datetime, timedelta, timezone

from helpers import makeContactWithMessages

from plumes_crm.repositories.followups import FollowupRepository
from plumes_crm.repositories.threadSummaries import ThreadSummaryRepository

NOW = datetime.now(timezone.utc)


def addThread(db, conn, contactId, messageId, threadKey, daysAgo, summary="résumé"):
  ThreadSummaryRepository(db).upsert(
    contactId=contactId,
    threadKey=threadKey,
    summary=summary,
    categories=["x"],
    messageCount=1,
    lastMessageAt=NOW - timedelta(days=daysAgo),
    lastSyncedMessageId=messageId,
    llmModel="m",
    conn=conn,
  )


def addFollowup(db, conn, contactId, threadKey):
  FollowupRepository(db).upsertState(
    contactId=contactId, threadKey=threadKey, signature="s", now=NOW, conn=conn
  )


def forContact(rows, contactId):
  return [r for r in rows if r["contact_id"] == contactId]


def testLatestPerContactKeepsMostRecentThreadOnly(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-old", 10)
  addThread(db, conn, contactId, ids[1], "t-new", 5)
  rows = forContact(ThreadSummaryRepository(db).getLatestPerContact(365, conn), contactId)
  assert [r["thread_key"] for r in rows] == ["t-new"]


def testLatestPerContactIgnoresOldAndEmptySummaries(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-ancien", 400)
  addThread(db, conn, contactId, ids[1], "t-vide", 1, summary="   ")
  rows = forContact(ThreadSummaryRepository(db).getLatestPerContact(365, conn), contactId)
  assert rows == []


def testListToCheckOrdersMostRecentThreadFirst(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-old", 10)
  addThread(db, conn, contactId, ids[1], "t-new", 5)
  addFollowup(db, conn, contactId, "t-old")
  addFollowup(db, conn, contactId, "t-new")
  rows = forContact(FollowupRepository(db).listToCheck(conn), contactId)
  assert [r["thread_key"] for r in rows] == ["t-new", "t-old"]
  assert rows[0]["summary"] == "résumé" and "followup_id" in rows[0]


def testListToCheckSkipsDecidedFollowups(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-old", 10)
  addThread(db, conn, contactId, ids[1], "t-new", 5)
  addFollowup(db, conn, contactId, "t-old")
  addFollowup(db, conn, contactId, "t-new")
  FollowupRepository(db).dismiss(contactId=contactId, threadKey="t-old", now=NOW, conn=conn)
  rows = forContact(FollowupRepository(db).listToCheck(conn), contactId)
  assert [r["thread_key"] for r in rows] == ["t-new"]


def testCountToFollowUpCountsOnlyThatStatus(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-a", 10)
  addThread(db, conn, contactId, ids[1], "t-b", 5)
  addFollowup(db, conn, contactId, "t-a")
  addFollowup(db, conn, contactId, "t-b")
  repo = FollowupRepository(db)
  before = repo.countToFollowUp(conn)
  repo.saveEvaluation(contactId=contactId, threadKey="t-a", status="to_follow_up",
                      reason="r", suggestedAction="a", now=NOW, conn=conn)
  repo.saveEvaluation(contactId=contactId, threadKey="t-b", status="no_followup",
                      reason="r", suggestedAction=None, now=NOW, conn=conn)
  assert repo.countToFollowUp(conn) == before + 1


def testListToFollowUpJoinsContactAndKeepsThreadlessRows(db, conn):
  contactId, ids = makeContactWithMessages(db, conn)
  addThread(db, conn, contactId, ids[0], "t-new", 5)
  addFollowup(db, conn, contactId, "t-new")
  addFollowup(db, conn, contactId, "t-fantome")
  repo = FollowupRepository(db)
  for key in ("t-new", "t-fantome"):
    repo.saveEvaluation(contactId=contactId, threadKey=key, status="to_follow_up",
                        reason="r", suggestedAction="a", now=NOW, conn=conn)
  rows = forContact(repo.listToFollowUp(conn), contactId)
  assert [r["thread_key"] for r in rows] == ["t-new", "t-fantome"]
  assert rows[0]["contact_name"] == "R" and rows[0]["summary"] == "résumé"
  assert rows[1]["summary"] is None
