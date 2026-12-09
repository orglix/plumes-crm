from plumes_crm.addresses import firstOtherAddress, parseAddressList, parseFirstAddress

ME = {"moi@example.invalid", "contact@example.invalid"}


def testSingleAddressWithName():
  assert parseFirstAddress("Alice <A@Example.invalid>") == ("Alice", "a@example.invalid")


def testSingleAddressWithoutName():
  assert parseFirstAddress("a@example.invalid") == ("", "a@example.invalid")


def testSeveralAddressesAreAllRead():
  header = "Alice <a@example.invalid>, Bob <b@example.invalid>"
  assert parseAddressList(header) == [("Alice", "a@example.invalid"), ("Bob", "b@example.invalid")]


def testFirstAddressOfSeveral():
  assert parseFirstAddress("Alice <a@example.invalid>, Bob <b@example.invalid>")[1] == "a@example.invalid"


def testQuotedNameWithComma():
  assert parseFirstAddress('"Dupont, Jean" <j@example.invalid>') == ("Dupont, Jean", "j@example.invalid")


def testEmptyHeaders():
  assert parseFirstAddress("") == ("", "")
  assert parseFirstAddress(None) == ("", "")
  assert parseFirstAddress("undisclosed-recipients:;") == ("", "")


def testOtherAddressSkipsOwnEmails():
  header = "Moi <moi@example.invalid>, Bob <b@example.invalid>"
  assert firstOtherAddress(header, ME) == ("Bob", "b@example.invalid")


def testOtherAddressWithSeveralRecipientsOutbound():
  header = "Alice <a@example.invalid>, Bob <b@example.invalid>"
  assert firstOtherAddress(header, ME) == ("Alice", "a@example.invalid")


def testOtherAddressFallsBackToFirstWhenAllOwn():
  assert firstOtherAddress("moi@example.invalid", ME) == ("", "moi@example.invalid")
