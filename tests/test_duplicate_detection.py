from plumes_crm.merge_service import (
  _identifier_prefix,
  _name_signature,
  selectDuplicateCandidates,
)


def contact(id, name, identifiers=(), messages=0):
  return {
    "id": id,
    "name": name,
    "last_interaction_at": None,
    "message_count": messages,
    "channels": [{"id": i, "channel": "gmail", "identifier": x} for i, x in enumerate(identifiers)],
  }


def testSameNameReversedFlagsPairAndMostMessagesWins():
  a = contact(1, "Jean Dupont", ["a@x.invalid"], messages=1)
  b = contact(2, "Dupont Jean", ["b@y.invalid"], messages=5)
  [candidate] = selectDuplicateCandidates([a, b], set(), 30)
  assert candidate["reasons"] == ["Nom identique / inversé"]
  assert candidate["master"]["id"] == 2 and candidate["duplicate"]["id"] == 1


def testTieOnMessageCountKeepsFirstContactAsMaster():
  a = contact(1, "Jean Dupont", messages=3)
  b = contact(2, "Dupont Jean", messages=3)
  [candidate] = selectDuplicateCandidates([a, b], set(), 30)
  assert candidate["master"]["id"] == 1


def testCloseIdentifierAfterRemovingSeparators():
  a = contact(1, "Marie Curie", ["marie.curie@x.invalid"])
  b = contact(2, "M. C.", ["mariecurie@y.invalid"])
  [candidate] = selectDuplicateCandidates([a, b], set(), 30)
  assert candidate["reasons"] == ["Identifiant proche (mariecurie)"]


def testBothReasonsAreListedNameFirst():
  a = contact(1, "Jean Dupont", ["jeandupont@x.invalid"])
  b = contact(2, "Dupont Jean", ["jean.dupont@y.invalid"])
  [candidate] = selectDuplicateCandidates([a, b], set(), 30)
  assert candidate["reasons"] == ["Nom identique / inversé", "Identifiant proche (jeandupont)"]


def testShortNamesAndShortPrefixesAreNotEnough():
  a = contact(1, "Al", ["ab@x.invalid"])
  b = contact(2, "Al", ["ab@y.invalid"])
  assert selectDuplicateCandidates([a, b], set(), 30) == []


def testSystemAddressesAreNeverProposed():
  a = contact(1, "Jean Dupont", ["wordpress@plumes-creatives.fr"])
  b = contact(2, "Dupont Jean")
  assert selectDuplicateCandidates([a, b], set(), 30) == []


def testIgnoredPairIsSkippedWhateverTheOrder():
  a = contact(2, "Anne Martin")
  b = contact(1, "Martin Anne")
  assert selectDuplicateCandidates([a, b], {(1, 2)}, 30) == []


def testLimitStopsTheSearch():
  contacts = [contact(i, "Paul Durand") for i in range(1, 4)]
  assert len(selectDuplicateCandidates(contacts, set(), 2)) == 2


def testNameSignatureSortsWordsByCodePointAndKeepsAccents():
  assert _name_signature("Dupont, Jean") == "dupont jean"
  assert _name_signature("Élodie Müller") == "müller élodie"
  assert _name_signature(None) == "" and _name_signature("") == ""


def testIdentifierPrefixDropsDomainAndSeparators():
  assert _identifier_prefix("J.Du_pont@gmail.com") == "jdupont"
  assert _identifier_prefix("@Jean.Dupont-x@gmail.com") == "jeandupontx"
  assert _identifier_prefix(None) == ""
