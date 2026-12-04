from datetime import datetime, date, timedelta, timezone
import json
import re
from typing import Any

from plumes_crm.database import get_db_connection
from plumes_crm.llm import AllModelsTPDExhausted, LLMCaller


def _normalizeTimestamp(val: Any) -> str:
  if val is None:
    return ""
  if isinstance(val, (datetime, date)):
    return val.isoformat()
  if isinstance(val, str):
    return val.strip()
  return str(val)


def _rowsToDicts(cur, rows) -> list[dict[str, Any]]:
  if not rows:
    return []
  if isinstance(rows[0], dict):
    return [dict(r) for r in rows]
  cols = [desc[0] for desc in cur.description]
  return [dict(zip(cols, r)) for r in rows]


class FollowUpTool:
  VALID_STATUSES = {
    "to_check",
    "to_follow_up",
    "no_followup",
    "dismissed",
    "snoozed",
  }

  def __init__(self, llm_caller: LLMCaller | None = None):
    self.llm = llm_caller or LLMCaller()

  @staticmethod
  def buildThreadSignature(row: dict[str, Any]) -> str:
    last_msg_at = _normalizeTimestamp(row.get("last_message_at"))
    updated_at = _normalizeTimestamp(row.get("updated_at"))
    msg_id = row["last_synced_message_id"] if row.get("last_synced_message_id") is not None else ""
    msg_count = row.get("message_count", 0)
    return f"{msg_count}:{msg_id}:{last_msg_at}:{updated_at}"

  def fetchLatestThreadsPerContact(self, max_age_days: int = 365) -> list[dict[str, Any]]:
    sql = """
            SELECT DISTINCT ON (contact_id)
                id,
                contact_id,
                thread_key,
                summary,
                categories,
                message_count,
                last_message_at,
                last_synced_message_id,
                updated_at
            FROM threads
            WHERE summary IS NOT NULL
              AND btrim(summary) <> ''
              AND COALESCE(last_message_at, updated_at, created_at) >= (NOW() AT TIME ZONE 'utc') - (%s * INTERVAL '1 day')
            ORDER BY
                contact_id,
                COALESCE(last_message_at, updated_at, created_at) DESC,
                id DESC
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql, (max_age_days,))
        cols = [desc[0] for desc in cur.description]
        return _rowsToDicts(cur, cur.fetchall())  # [dict(zip(cols, r)) for r in cur.fetchall()]

  def syncThreadStates(self, threads: list[dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc)
    upsert_sql = """
            INSERT INTO followup (
                contact_id, thread_key, status, source_signature, updated_at
            )
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (contact_id, thread_key) DO UPDATE SET
                status = CASE
                    WHEN followup.source_signature IS DISTINCT FROM EXCLUDED.source_signature
                        THEN 'to_check'
                    WHEN followup.status = 'snoozed'
                         AND followup.snoozed_until IS NOT NULL
                         AND followup.snoozed_until <= EXCLUDED.updated_at
                        THEN 'to_check'
                    ELSE followup.status
                END,
                snoozed_until = CASE
                    WHEN followup.source_signature IS DISTINCT FROM EXCLUDED.source_signature
                        THEN NULL
                    ELSE followup.snoozed_until
                END,
                source_signature = EXCLUDED.source_signature,
                updated_at = EXCLUDED.updated_at
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        for t in threads:
          sig = self.buildThreadSignature(t)
          cur.execute(
            upsert_sql,
            (t["contact_id"], t["thread_key"], "to_check", sig, now),
          )
      conn.commit()

  def fetchThreadsToCheck(self) -> list[dict[str, Any]]:
    sql = """
            SELECT
                f.id AS followup_id,
                f.contact_id,
                f.thread_key,
                f.source_signature,
                t.summary,
                t.categories,
                t.message_count,
                t.last_message_at,
                t.updated_at
            FROM followup f
            JOIN threads t
              ON t.contact_id = f.contact_id
             AND t.thread_key = f.thread_key
            WHERE f.status = 'to_check'
            ORDER BY t.last_message_at DESC NULLS LAST, f.id ASC
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql)
        cols = [desc[0] for desc in cur.description]
        return _rowsToDicts(cur, cur.fetchall())

  def buildPromptMessages(self, thread: dict[str, Any]) -> list[dict[str, str]]:
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    last_msg_at = _normalizeTimestamp(thread.get("last_message_at")) or "inconnue"
    categories = ", ".join(thread.get("categories") or []) or "aucune"

    system_msg = (
      "Tu es un assistant CRM pragmatique. Tu analyses UNIQUEMENT le résumé du "
      "dernier thread d'un contact pour décider s'il est utile de proposer une "
      "relance (follow-up) à la date du jour.\n\n"
      "Règles de décision :\n"
      "1. Réponds should_followup=true s'il existe un projet, une prestation, un "
      "devis ou un recontact envisagé/convenu qui n'a pas encore abouti : même "
      "si le client avait dit qu'il recontacterait plus tard (ex. quand un "
      "manuscrit est prêt ou à une période donnée), une relance douce est "
      "pertinente pour lui rappeler qu'on est disponible et prendre des nouvelles.\n"
      "2. Réponds should_followup=false si :\n"
      "   - l'échange est clos ou purement ponctuel/informatif sans suite à "
      "accompagner (ex. simples vœux, demande déjà entièrement traitée, refus) ;\n"
      "   - l'événement/atelier/séance mentionné est déjà ancien et passé sans "
      "enjeu de suivi ouvert.\n"
      "3. Ne déduis JAMAIS qu'un lien (Zoom, visio, document) ou un message n'a "
      "pas été envoyé simplement parce qu'il n'apparaît pas dans le résumé.\n"
      "4. Appuie 'reason' et 'suggested_action' uniquement sur des faits "
      "présents dans le résumé.\n\n"
      "Réponds UNIQUEMENT par un JSON valide, sans markdown ni texte autour :\n"
      '{"should_followup": bool, "reason": "string court en français", '
      '"suggested_action": "string court en français ou null"}'
    )

    user_msg = (
      f"Date du jour : {today_str}\n"
      f"Contact ID : {thread['contact_id']}\n"
      f"Thread : {thread['thread_key']}\n"
      f"Dernier message : {last_msg_at}\n"
      f"Catégories : {categories}\n"
      f"Résumé :\n{thread['summary']}"
    )

    return [
      {"role": "system", "content": system_msg},
      {"role": "user", "content": user_msg},
    ]

  @staticmethod
  def parseLlmDecision(raw_content: str) -> dict[str, Any]:
    cleaned = raw_content.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    data = json.loads(cleaned)
    should_followup = bool(data.get("should_followup", False))
    reason = (data.get("reason") or "").strip() or None
    suggested_action = data.get("suggested_action")
    if isinstance(suggested_action, str):
      suggested_action = suggested_action.strip() or None
    else:
      suggested_action = None
    return {
      "should_followup": should_followup,
      "reason": reason,
      "suggested_action": suggested_action,
    }

  def saveEvaluation(
    self,
    contact_id: int,
    thread_key: str,
    should_followup: bool,
    reason: str | None,
    suggested_action: str | None,
  ) -> None:
    now = datetime.now(timezone.utc)
    new_status = "to_follow_up" if should_followup else "no_followup"
    sql = """
            UPDATE followup
            SET
                status = %s,
                reason = %s,
                suggested_action = %s,
                snoozed_until = NULL,
                evaluated_at = %s,
                updated_at = %s
            WHERE contact_id = %s
              AND thread_key = %s
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          sql,
          (
            new_status,
            reason,
            suggested_action,
            now,
            now,
            contact_id,
            thread_key,
          ),
        )
      conn.commit()

  def runEvaluation(self) -> dict[str, int]:
    latest_threads = self.fetchLatestThreadsPerContact()
    self.syncThreadStates(latest_threads)
    to_check = self.fetchThreadsToCheck()

    stats = {"evaluated": 0, "to_follow_up": 0, "no_followup": 0, "errors": 0}

    for item in to_check:
      ctx = f"contact_id={item['contact_id']} thread={item['thread_key']}"
      messages = self.buildPromptMessages(item)
      try:
        response, _model = self.llm.complete(
          messages=messages,
          temperature=0.2,
          timeout=30,
          context_label=ctx,
        )
        content = response.choices[0].message.content or ""
        decision = self.parseLlmDecision(content)
        self.saveEvaluation(
          contact_id=item["contact_id"],
          thread_key=item["thread_key"],
          should_followup=decision["should_followup"],
          reason=decision["reason"],
          suggested_action=decision["suggested_action"],
        )
        stats["evaluated"] += 1
        if decision["should_followup"]:
          stats["to_follow_up"] += 1
        else:
          stats["no_followup"] += 1
      except AllModelsTPDExhausted:
        raise
      except Exception:
        logger.exception("Erreur pendant l'évaluation de la relance")
        stats["errors"] += 1

    return stats

  def ignoreFollowUp(self, contact_id: int, thread_key: str) -> None:
    now = datetime.now(timezone.utc)
    sql = """
            UPDATE followup
            SET
                status = 'dismissed',
                snoozed_until = NULL,
                decided_at = %s,
                updated_at = %s
            WHERE contact_id = %s
              AND thread_key = %s
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql, (now, now, contact_id, thread_key))
      conn.commit()

  def snoozeFollowUp(
    self,
    contact_id: int,
    thread_key: str,
    days: int = 7,
  ) -> datetime:
    now = datetime.now(timezone.utc)
    until = now + timedelta(days=days)
    sql = """
            UPDATE followup
            SET
                status = 'snoozed',
                snoozed_until = %s,
                decided_at = %s,
                updated_at = %s
            WHERE contact_id = %s
              AND thread_key = %s
        """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql, (until, now, now, contact_id, thread_key))
      conn.commit()
    return until

  def snoozeOneWeek(self, contact_id: int, thread_key: str) -> datetime:
    return self.snoozeFollowUp(contact_id, thread_key, days=7)

  def snoozeOneMonth(self, contact_id: int, thread_key: str) -> datetime:
    return self.snoozeFollowUp(contact_id, thread_key, days=30)

  def countFollowUpsToDo(self) -> int:
    sql = "SELECT COUNT(*) AS cnt FROM followup WHERE status = 'to_follow_up'"
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql)
        row = cur.fetchone()
        if row is None:
          return 0
        return row["cnt"] if isinstance(row, dict) else row[0]

  def listFollowUpsToDo(self) -> list[dict[str, Any]]:
    sql = """
      SELECT
          f.id,
          f.contact_id,
          f.thread_key,
          f.status,
          f.reason,
          f.suggested_action,
          f.evaluated_at,
          c.name AS contact_name,
          c.email AS contact_email,
          c.instagram_handle AS contact_instagram,
          t.categories,
          t.last_message_at,
          t.summary
      FROM followup f
      JOIN contacts c
        ON c.id = f.contact_id
      LEFT JOIN threads t
        ON t.contact_id = f.contact_id
       AND t.thread_key = f.thread_key
      WHERE f.status = 'to_follow_up'
      ORDER BY t.last_message_at ASC NULLS LAST, f.id ASC
    """
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(sql)
        return _rowsToDicts(cur, cur.fetchall())
        # return [_rowsToDicts(cur, r) for r in cur.fetchall()]
