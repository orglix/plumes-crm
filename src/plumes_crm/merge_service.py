import re
from typing import Any

from plumes_crm.db import Database
from plumes_crm.repositories.channels import ChannelRepository
from plumes_crm.repositories.contacts import ContactRepository
from plumes_crm.repositories.ignoredPairs import IgnoredPairRepository
from plumes_crm.repositories.messages import MessageRepository

SYSTEM_IDENTIFIERS: set[str] = {
  "wordpress@plumes-creatives.fr",
}


def _has_system_identifier(contact: dict[str, Any]) -> bool:
  for ch in contact.get("channels") or []:
    ident = (ch.get("identifier") or "").strip().lower()
    if ident in SYSTEM_IDENTIFIERS:
      return True
  return False


def _system_identifier_among(identifiers: list[str | None]) -> str | None:
  for identifier in identifiers:
    ident = (identifier or "").strip().lower()
    if ident in SYSTEM_IDENTIFIERS:
      return ident
  return None


def _name_signature(name: str | None) -> str:
  if not name:
    return ""
  tokens = sorted(re.findall(r"[a-zà-ÿ0-9]+", name.lower()))
  return " ".join(tokens)


def _identifier_prefix(identifier: str | None) -> str:
  if not identifier:
    return ""
  local = identifier.lower().strip().lstrip("@").split("@")[0]
  return re.sub(r"[._-]+", "", local)


def selectDuplicateCandidates(
  contacts: list[dict[str, Any]],
  ignored: set[tuple[int, int]],
  limit: int,
) -> list[dict[str, Any]]:
  """Paires de contacts susceptibles d'être la même personne (aucun accès à la base)."""
  candidates: list[dict[str, Any]] = []
  seen_pairs: set[tuple[int, int]] = set()

  for i in range(len(contacts)):
    for j in range(i + 1, len(contacts)):
      a, b = contacts[i], contacts[j]
      if _has_system_identifier(a) or _has_system_identifier(b):
        continue
      pair_key = (min(a["id"], b["id"]), max(a["id"], b["id"]))
      if pair_key in ignored or pair_key in seen_pairs:
        continue

      reasons: list[str] = []
      sig_a, sig_b = _name_signature(a["name"]), _name_signature(b["name"])
      if sig_a and len(sig_a) >= 4 and sig_a == sig_b:
        reasons.append("Nom identique / inversé")

      prefixes_a = {_identifier_prefix(ch["identifier"]) for ch in a["channels"]} - {""}
      prefixes_b = {_identifier_prefix(ch["identifier"]) for ch in b["channels"]} - {""}
      common_prefixes = {p for p in (prefixes_a & prefixes_b) if len(p) >= 5}
      if common_prefixes:
        reasons.append(f"Identifiant proche ({', '.join(common_prefixes)})")

      if reasons:
        seen_pairs.add(pair_key)
        # Par défaut, celui avec le plus de messages devient le contact maître
        master, duplicate = (a, b) if a["message_count"] >= b["message_count"] else (b, a)
        candidates.append(
          {
            "master": master,
            "duplicate": duplicate,
            "reasons": reasons,
          }
        )
        if len(candidates) >= limit:
          return candidates

  return candidates


def find_duplicate_candidates(limit: int = 30) -> list[dict[str, Any]]:
  """Détecte les paires de contacts susceptibles d'être la même personne."""
  database = Database.fromEnv()
  with database.open() as conn:
    contacts = ContactRepository(database).listForDuplicateDetection(conn)
    ignored = IgnoredPairRepository(database).listAll(conn)
  return selectDuplicateCandidates(contacts, ignored, limit)


def merge_contacts(master_id: int, duplicate_id: int) -> dict[str, Any]:
  """Fusionne duplicate_id dans master_id dans une transaction atomique."""
  if master_id == duplicate_id:
    raise ValueError("Impossible de fusionner un contact avec lui-même.")

  database = Database.fromEnv()
  channels = ChannelRepository(database)
  with database.open() as conn:
    sys_master = _system_identifier_among(channels.listIdentifiers(master_id, conn))
    sys_dup = _system_identifier_among(channels.listIdentifiers(duplicate_id, conn))
    if sys_master or sys_dup:
      blocked = sys_master or sys_dup
      raise ValueError(f"Fusion bloquée : l'adresse système '{blocked}' ne peut pas être fusionnée.")

    # L'ordre compte : channels (CASCADE) et messages (SET NULL) doivent être déplacés
    # avant la suppression du doublon.
    # 1. Rattacher les channels du doublon au maître
    channels.moveAll(duplicate_id, master_id, conn)
    # 2. Rattacher tous les messages au maître
    MessageRepository(database).moveAll(duplicate_id, master_id, conn)
    # 3. Nettoyer les paires ignorées obsolètes et recalculer last_interaction_at
    IgnoredPairRepository(database).deleteInvolving(duplicate_id, conn)
    contacts = ContactRepository(database)
    master = contacts.recalculateLastInteraction(master_id, conn)
    # 4. Supprimer la fiche doublon
    contacts.delete(duplicate_id, conn)
    conn.commit()
  return {"merged_into": master, "deleted_id": duplicate_id}


def ignore_duplicate_pair(id_1: int, id_2: int) -> None:
  """Enregistre deux contacts comme distincts pour ne plus les proposer."""
  IgnoredPairRepository(Database.fromEnv()).add(id_1, id_2)
