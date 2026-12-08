import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
  databaseUrl: str

  @classmethod
  def fromEnv(cls) -> "Settings":
    try:
      databaseUrl = os.environ["DATABASE_URL"]
    except KeyError:
      raise RuntimeError("DATABASE_URL manquante (voir .env / docker-compose)") from None
    return cls(databaseUrl=databaseUrl)
