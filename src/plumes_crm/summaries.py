from collections import defaultdict
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import time
from typing import Any, Callable

from plumes_crm.database import get_db_connection
from plumes_crm.crm_tools import get_contact_messages
from plumes_crm.llm import LLMCaller, AllModelsTPDExhausted, MAX_PROMPT_CHARS, MAX_SINGLE_MSG_CHARS
from plumes_crm.thread import Thread
from plumes_crm.message import Message

ALLOWED_CATEGORIES: tuple[str, ...] = (
  "coaching",
  "beta-lecture",
  "ateliers",
  "autres",
)

logger = logging.getLogger(__name__)

prompt_file = Path("config/system_prompt.txt")
if prompt_file.exists():
  BASE_SUMMARY_PROMPT = prompt_file.read_text(encoding="utf-8").strip()
else:
  raise ValueError("No System Prompt found")


# Fonction attendue : prend le prompt final (str) et retourne la réponse brute du LLM (str).
LlmCompleteFn = Callable[[str], str]

# Fonction attendue : prend (contact_id: int, limit: int | None) et retourne une liste de dicts
# représentant les messages nettoyés du contact (sans pièces jointes).
FetchContactMessagesFn = Callable[[int, int | None], list[dict[str, Any]]]


def complete_summary_prompt(prompt: str, max_rate_limit_retries: int = 2, ctx: str = "") -> str:
  caller = LLMCaller()
  for attempt in range(max_rate_limit_retries + 1):
    try:
      response, model = caller.complete(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        timeout=60,
        context_label=ctx,
      )
      return response.choices[0].message.content or "", model
    except AllModelsTPDExhausted as exc:
      logger.error("%s Arrêt automatique du script.", exc)
      raise AllModelsTPDExhausted("Tous les modèles (principal et fallbacks) ont atteint leur quota TPD.")
  return ""

def _build_prompt(
  transcript_msgs: list[str] | str,
  base_prompt: str = BASE_SUMMARY_PROMPT,
  summary: str | None = None,
) -> str:
  allowed_str = ", ".join(ALLOWED_CATEGORIES)
  transcript = (
    "\n\n".join(transcript_msgs)
    if isinstance(transcript_msgs, list)
    else transcript_msgs
  )
  if summary:
    payload = (
      "Résumé actuel du thread à mettre à jour avec les nouveaux messages :\n"
      f"{summary}\n\n"
      f"{transcript}"
    )
  else:
    payload = transcript

  return (
    f"{base_prompt}\n\n"
    f"Classe également cet échange dans une ou plusieurs catégories parmi : [{allowed_str}]. "
    "Un échange peut appartenir à plusieurs catégories si pertinent. "
    "Utilise 'autres' uniquement si aucune autre catégorie ne convient.\n\n"
    "N'utilise aucun tool externe.\n\n"
    "Réponds UNIQUEMENT avec un objet JSON valide de la forme exacte :\n"
    '{"summary": "texte du résumé", "categories": ["categorie1", "categorie2"]}\n\n'
    f"{payload}"
  )

def _is_split_continuation(msg: Message) -> bool:
  return msg.extractCleanText().startswith("[Extrait ")

def _build_next_prompt_batch(
  remaining_msgs: list[Message],
  contact_id: int,
  thread_key: str,
  base_prompt: str,
  summary: str | None,
  max_prompt_chars: int = MAX_PROMPT_CHARS,
) -> tuple[str, list[Message], bool]:
  batch: list[Message] = []
  chosen_prompt: str | None = None

  for msg in remaining_msgs:
    candidate = [*batch, msg]
    transcripts = [m.getTranscript(contact_id, thread_key) for m in candidate]
    candidate_prompt = _build_prompt(transcripts, base_prompt=base_prompt, summary=summary)

    if len(candidate_prompt) <= max_prompt_chars or not batch:
      batch = candidate
      chosen_prompt = candidate_prompt
    else:
      break

  assert chosen_prompt is not None
  rest_idx = len(batch)
  continues_split = (
    rest_idx < len(remaining_msgs) and _is_split_continuation(remaining_msgs[rest_idx])
  )
  return chosen_prompt, batch, continues_split


def _parse_llm_response_with_meta(raw_response: str) -> tuple[str, list[str], bool]:
  cleaned = raw_response.strip()
  # Retire d'éventuelles balises ```json ... ``` si le modèle en ajoute
  if cleaned.startswith("```"):
    lines = cleaned.splitlines()
    if lines and lines[0].startswith("```"):
      lines = lines[1:]
    if lines and lines[-1].strip() == "```":
      lines = lines[:-1]
    cleaned = "\n".join(lines).strip()

  try:
    payload = json.loads(cleaned)
  except json.JSONDecodeError:
    # Repli : texte brut considéré comme résumé, catégorie par défaut 'autres'
    return cleaned, ["autres"], True

  if not isinstance(payload, dict):
    return cleaned, ["autres"], True

  summary = str(payload.get("summary") or "").strip()
  if not summary:
    return "", ["autres"], True

  raw_cats = payload.get("categories")
  categories: list[str] = []
  used_fallback = False

  if isinstance(raw_cats, list):
    for cat in raw_cats:
      if not isinstance(cat, str):
        continue
      normalized = cat.strip().lower()
      if normalized in ALLOWED_CATEGORIES and normalized not in categories:
        categories.append(normalized)
  else:
    used_fallback = True

  if not categories:
    categories = ["autres"]
    used_fallback = True

  return summary, categories, used_fallback


def _get_target_contact_ids(cur: Any, contact_ids: list[int] | None = None) -> list[int]:
  if contact_ids is not None:
    return [int(cid) for cid in contact_ids]

  cur.execute(
    """
      SELECT id
      FROM contacts
      WHERE COALESCE(is_ignored, false) = false
      ORDER BY id ASC
      """
  )
  return [row["id"] if isinstance(row, dict) else row[0] for row in cur.fetchall()]



@dataclass
class SummaryRunStats:
  contacts_processed: int = 0
  threads_found: int = 0
  threads_skipped_unchanged: int = 0
  threads_updated: int = 0
  threads_failed: int = 0


def _split_oversized_msg(
    msg: dict, max_chars: int = MAX_SINGLE_MSG_CHARS
) -> list[dict]:
  content = msg.get("content")
  if not isinstance(content, str) or len(content) <= max_chars:
    return [msg]

  parts: list[dict] = []
  total_parts = (len(content) + max_chars - 1) // max_chars
  start = 0
  idx = 1

  while start < len(content):
    end = min(start + max_chars, len(content))
    if end < len(content):
      nl = content.rfind("\n", start + max_chars // 2, end)
      if nl != -1:
        end = nl + 1

    piece = content[start:end].strip()
    logger.debug("Splitted message, part lenght is : %d", (len(piece)))
    if piece:
      cloned = dict(msg)
      cloned["content"] = f"[Extrait {idx}/{total_parts}]\n{piece}"
      parts.append(cloned)
      idx += 1
    start = end
  return parts or [msg]

def _normalize_thread_msgs(thread_msgs: list[dict], max_chars: int = MAX_SINGLE_MSG_CHARS) -> list[dict]:
  normalized: list[dict] = []
  for msg in thread_msgs:
    normalized.extend(_split_oversized_msg(msg, max_chars=max_chars))
  return normalized

def _call_with_pacing(
    prompt: str,
    ctx: str,
    complete_llm,
    min_interval_sec: float,
    last_llm_call_at: float | None,
) -> tuple[str, float]:
  if min_interval_sec > 0 and last_llm_call_at is not None:
    elapsed = time.monotonic() - last_llm_call_at
    if elapsed < min_interval_sec:
      time.sleep(min_interval_sec - elapsed)
  call_ts = time.monotonic()
  out, llm_model = complete_llm(prompt, ctx=ctx)
  return out, call_ts, llm_model


def _split_msgs_by_chars(
    contact_id: int,
    thread_key: str,
    thread_msgs: list[dict],
    max_chars: int = 9_500,
) -> list[list[dict]]:
  chunks: list[list[dict]] = []
  current: list[dict] = []
  current_len = 0

  for msg in thread_msgs:
    msg_transcript = _build_transcript(contact_id, thread_key, [msg])
    msg_len = len(msg_transcript)
    if current and (current_len + msg_len > max_chars):
      chunks.append(current)
      current = [msg]
      current_len = msg_len
    else:
      current.append(msg)
      current_len += msg_len

  if current:
    chunks.append(current)
  return chunks


def generate_thread_summaries(
  complete_llm: LlmCompleteFn = complete_summary_prompt,
  fetch_messages: FetchContactMessagesFn = get_contact_messages,
  contact_ids: list[int] | None = None,
  messages_limit_per_contact: int | None = None,
  min_interval_sec: int = 2,
  base_prompt: str = BASE_SUMMARY_PROMPT,
  force: bool = False,
) -> int:
  """Génère et met à jour les résumés et catégories par thread dans `thread`."""
  last_llm_call_at = None
  with get_db_connection() as conn:
    with conn.cursor() as cur:
      target_contacts = _get_target_contact_ids(cur, contact_ids=contact_ids)
      logger.info("Traitement des résumés pour %d contact(s)...", len(target_contacts))

      for contact_id in target_contacts:
        SummaryRunStats.contacts_processed += 1
        raw_messages = [Message(x) for x in fetch_messages(contact_id, messages_limit_per_contact)]
        if not raw_messages:
          continue

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for msg in raw_messages: # Group message by thread
          if not msg.extractCleanText():
            continue
          t_key = msg.getThreadKey()
          grouped[t_key].append(msg)

        try: # Generate one summary per thread -> another method ? XXX
          for thread_key, thread_msgs in grouped.items():
            thread = Thread(thread_msgs)
            SummaryRunStats.threads_found += 1
            categories = []
            total_msgs = len(thread_msgs)

            # Check if thread needs to be updated
            is_updatable, last_sync_id = thread.isUpdatable(thread_msgs[-1].getId(), contact_id, thread_key)
            if not is_updatable  and not force:
              SummaryRunStats.threads_skipped_unchanged += 1
              continue

            summary = None
            last_dt = None
            if not(force or not last_sync_id):
              summary = thread.getSummary(contact_id, thread_key)
              last_dt = thread.getLastMessageAt(contact_id, thread_key)
              if summary and last_dt is not None:
                thread_msgs = [
                  x for x in thread_msgs
                  if x.getSentAt() is not None and x.getSentAt() > last_dt
                ]

            remaining_msgs = len(thread_msgs)
            already_synced = total_msgs - remaining_msgs
            if remaining_msgs < total_msgs:
              base_ctx = (
                f"contact_id={contact_id} thread={thread_key} "
                f"msgs={remaining_msgs}/{total_msgs} (already_synced={already_synced})"
              )
            else:
              base_ctx = f"contact_id={contact_id} thread={thread_key} msgs={total_msgs}"

            if not thread_msgs:
              continue
            normalized_msgs = [Message(x) for x in _normalize_thread_msgs([m.msg for m in thread_msgs])]
            offset = 0
            last_synced_message_id = None
            categories = ["autres"]
            llm_failed = False

            try:
              while offset < len(normalized_msgs):
                pending = normalized_msgs[offset:]
                prompt, batch_msgs, continues_split = _build_next_prompt_batch(
                  pending,
                  contact_id=contact_id,
                  thread_key=thread_key,
                  base_prompt=base_prompt,
                  summary=summary,
                )
                step_ctx = f"{base_ctx} batch={len(batch_msgs)} split_cont={continues_split}"
                raw_llm_out, last_llm_call_at, llm_model = _call_with_pacing(
                  prompt,
                  step_ctx,
                  complete_llm,
                  min_interval_sec,
                  last_llm_call_at,
                )
                if not raw_llm_out or not raw_llm_out.strip():
                  logger.warning(
                    "Réponse LLM vide pour contact_id=%s thread_key=%s (%d msg(s)) — ignoré, sera retenté.",
                    contact_id,
                    thread_key,
                    len(thread_msgs),
                  )
                  SummaryRunStats.threads_failed += 1
                  llm_failed = True
                  break

                parsed_summary, parsed_cats, used_fallback = _parse_llm_response_with_meta(raw_llm_out)
                if not parsed_summary:
                  logger.warning(
                    "Résumé vide après parsing pour contact_id=%s thread_key=%s — ignoré, sera retenté. Extrait brut : %r",
                    contact_id,
                    thread_key,
                    raw_llm_out[:200],
                  )
                  SummaryRunStats.threads_failed += 1
                  llm_failed = True
                  break

                if used_fallback:
                  logger.warning(
                    "Parsing JSON en repli pour contact_id=%s thread_key=%s -> catégories=%s",
                    contact_id,
                    thread_key,
                    parsed_cats,
                  )

                summary = parsed_summary
                categories = parsed_cats
                offset += len(batch_msgs)

                if not continues_split:
                  last_synced_message_id = batch_msgs[-1].getId()
                  if batch_msgs[-1].getSentAt() is not None:
                    last_dt = batch_msgs[-1].getSentAt()
                  break
            except SystemError:
              raise
            except Exception as exc:
              logger.error(
                "Échec appel LLM pour contact_id=%s thread_key=%s (%d msg(s)) : %s — sera retenté au prochain passage.",
                contact_id,
                thread_key,
                len(thread_msgs),
                exc,
              )
              SummaryRunStats.threads_failed += 1
              continue

            if llm_failed or not last_synced_message_id:
              continue

            # <-- Ici vient ton cur.execute("INSERT INTO threads ...") existant
            cur.execute(
                """
                  INSERT INTO threads (
                      contact_id,
                      thread_key,
                      summary,
                      categories,
                      message_count,
                      last_message_at,
                      created_at,
                      updated_at,
                      last_synced_message_id,
                      llm_model
                  )
                  VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, %s, %s)
                  ON CONFLICT (contact_id, thread_key) DO UPDATE SET
                      summary = EXCLUDED.summary,
                      categories = EXCLUDED.categories,
                      last_synced_message_id = EXCLUDED.last_synced_message_id,
                      llm_model = EXCLUDED.llm_model,
                      message_count = EXCLUDED.message_count,
                      last_message_at = EXCLUDED.last_message_at,
                      updated_at = CURRENT_TIMESTAMP
                  """,
                (
                  contact_id,
                  thread_key,
                  summary,
                  categories,
                  len(thread_msgs),
                  last_dt,
                  last_synced_message_id,
                  llm_model,
                ),
              )
            if cur.rowcount != 1:
              logger.warning(
                "UPSERT inattendu (rowcount=%s) pour contact_id=%s thread_key=%s",
                cur.rowcount,
                contact_id,
                thread_key,
              )
              SummaryRunStats.threads_failed += 1
              continue

            SummaryRunStats.threads_updated += 1
            conn.commit()
        except AllModelsTPDExhausted:
            logger.info(
              "Résumé enregistré : contact_id=%s thread_key=%s categories=%s msgs=%d",
              contact_id,
              thread_key,
              categories,
              len(thread_msgs),
            )
            import sys
            sys.exit(0)
    logger.info(
      "Résumé enregistré : contact_id=%s thread_key=%s categories=%s msgs=%d",
      contact_id,
      thread_key,
      categories,
      len(thread_msgs),
    )
    conn.commit()

  #  logger.info("Génération terminée : %d résumé(s) de thread enregistré(s).", updated_count)
  return SummaryRunStats
