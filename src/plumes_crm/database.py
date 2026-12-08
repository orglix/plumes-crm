import os
import psycopg
from psycopg.rows import dict_row


def get_db_connection():
  # Récupère l'URL de la base depuis l'environnement (défini dans docker-compose)
  db_url = os.environ.get("DATABASE_URL", None)
  return psycopg.connect(db_url, row_factory=dict_row)


class DatabaseRepository:
  def __init__(self):
    pass

  def get_existing_gmail_ids(self) -> set[str]:
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          "SELECT external_id FROM messages WHERE channel = 'gmail' AND external_id IS NOT NULL"
        )
        return {row["external_id"] for row in cur.fetchall()}

  def get_messages_to_clean(self, channel: str = "gmail", limit: int | None = None) -> list[dict]:
    """Récupère les messages dont cleaned_content est encore NULL."""
    query = """
      SELECT id, external_id, subject, raw_payload
      FROM messages
      WHERE channel = %s AND cleaned_content IS NULL
      ORDER BY id ASC
    """
    params: list = [channel]
    if limit is not None:
      query += " LIMIT %s"
      params.append(limit)

    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()

  def update_cleaned_content(self, message_id: int, cleaned_content: str) -> None:
    """Met à jour cleaned_content pour un message donné."""
    with get_db_connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          "UPDATE messages SET cleaned_content = %s WHERE id = %s",
          (cleaned_content, message_id),
        )
        conn.commit()
