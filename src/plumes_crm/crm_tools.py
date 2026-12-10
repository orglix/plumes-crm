import json
import os

from plumes_crm.db import Database
from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.messages import MessageRepository

DEFAULT_MSG_LIMIT = int(os.getenv("CRM_MSG_LIMIT", "15"))
DEFAULT_MSG_MAX_CHARS = int(os.getenv("CRM_MSG_MAX_CHARS", "0"))  # 0 = pas de troncature


def search_contacts(query: str, limit: int = 10) -> str:
  """Recherche des contacts par nom ou adresse e-mail."""
  rows = ContactRepository(Database.fromEnv()).search(query, limit)
  return json.dumps(rows, default=str, ensure_ascii=False)


def get_contact_messages(
  contact_id: int | list[int],
  limit: int | None = None,
  max_chars: int | None = None,
) -> str:
  """Récupère les messages nettoyés d'un contact donné."""
  contact_ids = [contact_id] if isinstance(contact_id, int) else list(contact_id)
  effective_limit = limit if limit is not None else DEFAULT_MSG_LIMIT
  effective_max_chars = max_chars if max_chars is not None else DEFAULT_MSG_MAX_CHARS
  rows = MessageRepository(Database.fromEnv()).listForContacts(
    contact_ids, effective_limit, effective_max_chars
  )
  return json.dumps(rows, default=str, ensure_ascii=False)


def list_inactive_contacts(min_days: int = 14, limit: int = 20) -> str:
  """Liste les contacts dont le dernier message date d'au moins min_days jours."""
  rows = ContactRepository(Database.fromEnv()).listInactive(min_days, limit)
  return json.dumps(rows, default=str, ensure_ascii=False)
