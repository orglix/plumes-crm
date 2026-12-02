from datetime import datetime
from typing import Any


class Message:
  def __init__(self, msg: dict[str, Any]):
    self.msg = msg

  def getThreadKey(self) -> str:
    raw_thread = self.msg.get("thread_id")
    if raw_thread and str(raw_thread).strip():
      return str(raw_thread).strip()
    # Repli déterministe si thread_id est NULL pour éviter d'écraser des échanges distincts
    raise ValueError("No Thread Key")

  #    fallback_id = self.msg.get("id") or self.msg.get("external_id") or "unknown"
  #    return f"unthreaded:{fallback_id}"

  def extractCleanText(self) -> str:
    raw = self.msg.get("content")
    if raw is None:
      raw = self.msg.get("cleaned_content")
    if not isinstance(raw, str):
      return ""
    return raw.strip()

  def getSentAt(self) -> datetime | None:
    # XXX maybe we need a getParsedSentAt ?
    value = self.msg.get("sent_at")
    if value is None:
      return None
    if isinstance(value, datetime):
      return value
    if isinstance(value, str):
      try:
        return datetime.fromisoformat(value)
      except ValueError:
        return None
    return None

  def getId(self):
    return self.msg.get("id")

  def __getitem__(self, key):
    return self.msg.get(key)

  get = __getitem__

  def getTranscript(self, contact_id, thread_key):
    lines: list[str] = [
      f"Contact ID : {contact_id}",
      f"Thread : {thread_key}",
      "--- Début de l'échange ---",
    ]
    dt = self.getSentAt()
    ts = (
      dt.isoformat()
      if dt
      else (str(self.get("sent_at")) if self.get("sent_at") else "date inconnue")
    )
    channel = self.get("channel") or "canal inconnu"
    direction = self.get("direction") or "direction inconnue"
    sender = self.get("sender") or "expéditeur inconnu"
    subject = f" | Objet : {self['subject']}" if self.get("subject") else ""
    body = self.extractCleanText()
    lines.append(f"[{ts}] ({channel} / {direction}{subject}) {sender} :\n{body}")
    lines.append("--- Fin de l'échange ---")
    return "\n\n".join(lines)
