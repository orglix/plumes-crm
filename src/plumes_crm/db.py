from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from plumes_crm.config import Settings


class Database:
  def __init__(self, dsn: str):
    self.dsn = dsn

  @classmethod
  def fromEnv(cls) -> "Database":
    return cls(Settings.fromEnv().databaseUrl)

  def open(self) -> psycopg.Connection:
    """Nouvelle connexion (lignes en dict). `with db.open() as conn:` valide à la sortie."""
    return psycopg.connect(self.dsn, row_factory=dict_row)

  @contextmanager
  def use(self, conn: psycopg.Connection | None = None):
    """Réutilise `conn` si fournie (l'appelant gère la transaction), sinon en ouvre une."""
    if conn is not None:
      yield conn
    else:
      with self.open() as ownConn:
        yield ownConn


def get_db_connection():
  """Compatibilité : même contrat qu'avant. À supprimer quand plus aucun module ne l'importe."""
  return Database.fromEnv().open()
