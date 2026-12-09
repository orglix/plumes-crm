from collections.abc import Collection
from email.utils import getaddresses


def parseAddressList(header: str) -> list[tuple[str, str]]:
  """Toutes les adresses d'un en-tête : (nom, email en minuscules), sans les entrées vides."""
  return [
    (name.strip(), email.strip().lower())
    for name, email in getaddresses([header or ""])
    if email.strip()
  ]


def parseFirstAddress(header: str) -> tuple[str, str]:
  """Première adresse d'un en-tête, ou ('', '') s'il n'y en a aucune."""
  addresses = parseAddressList(header)
  return addresses[0] if addresses else ("", "")


def firstOtherAddress(header: str, ownEmails: Collection[str]) -> tuple[str, str]:
  """Première adresse qui n'est pas une des nôtres ; à défaut, la première tout court."""
  addresses = parseAddressList(header)
  for name, email in addresses:
    if email not in ownEmails:
      return name, email
  return addresses[0] if addresses else ("", "")
