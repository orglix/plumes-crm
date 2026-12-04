import asyncio
import logging
import uuid
from pydantic import BaseModel
from plumes_crm.assistant import run_chat_turn
import litellm
from fastapi import Form, Request, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from plumes_crm.merge_service import (
  find_duplicate_candidates,
  ignore_duplicate_pair,
  merge_contacts,
)
import json
import html
from plumes_crm.database import get_db_connection

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
  datefmt="%H:%M:%S",
)
logging.getLogger("LiteLLM").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

from pathlib import Path
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel
from plumes_crm.followuptool import FollowUpTool
from plumes_crm.llm import LLMCaller

followup_tool = FollowUpTool()
mail_llm = LLMCaller()

app = FastAPI(title="Plumes Créatives — Assistant CRM")


STATIC_DIR = Path(__file__).resolve().parent / "static"

# Si tu as aussi des assets (CSS/JS/images) dans static :
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# Stockage simple des historiques par session (en mémoire)
SESSIONS: dict[str, list[dict]] = {}


class ChatRequest(BaseModel):
  message: str
  session_id: str | None = None


class ChatResponse(BaseModel):
  reply: str
  session_id: str


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
  candidates = find_duplicate_candidates(limit=30)
  fu_count = followup_tool.countFollowUpsToDo()
  index_file = STATIC_DIR / "index.html"
  content = (
    index_file.read_text(encoding="utf-8")
    .replace("__DUPLICATE_COUNT__", str(len(candidates)))
    .replace("__FOLLOWUP_COUNT__", str(fu_count))
  )
  return HTMLResponse(content=content)


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
  session_id = req.session_id or str(uuid.uuid4())
  history = SESSIONS.setdefault(session_id, [])
  try:
    reply, updated_history = await run_chat_turn(history, req.message)
  except (litellm.ServiceUnavailableError, litellm.Timeout, Exception) as exc:
    raise HTTPException(
      status_code=503,
      detail="Les modèles Gemini sont temporairement surchargés (503). Réessaie dans quelques secondes.",
    ) from exc

  SESSIONS[session_id] = updated_history
  return ChatResponse(reply=reply, session_id=session_id)


@app.post("/api/reset")
async def reset(req: ChatRequest) -> dict[str, str]:
  if req.session_id and req.session_id in SESSIONS:
    del SESSIONS[req.session_id]
  return {"status": "ok"}


@app.get("/duplicates", response_class=HTMLResponse)
async def duplicates_page(msg: str | None = None):
  candidates = find_duplicate_candidates(limit=30)
  template_path = STATIC_DIR / "duplicates.html"
  raw_html = template_path.read_text(encoding="utf-8")

  safe_msg = html.escape(msg or "", quote=True).replace("\\", "\\\\").replace("\n", " ")
  payload = json.dumps(candidates, default=str, ensure_ascii=False).replace("</", "<\\/")

  rendered = raw_html.replace("__FLASH_MSG__", safe_msg).replace("__CANDIDATES_JSON__", payload)
  return HTMLResponse(content=rendered)


@app.post("/duplicates/merge")
async def handle_merge(
  master_id: int = Form(...),
  duplicate_id: int = Form(...),
):
  try:
    merge_contacts(master_id=master_id, duplicate_id=duplicate_id)
  except ValueError as exc:
    msg = urllib.parse.quote(str(exc))
    return RedirectResponse(url=f"/duplicates?msg={msg}", status_code=303)

  return RedirectResponse(
    url=f"/duplicates?msg=Contact+%23{duplicate_id}+fusionn%C3%A9+dans+%23{master_id}",
    status_code=303,
  )


@app.post("/duplicates/ignore")
async def handle_ignore(
  id_a: int = Form(...),
  id_b: int = Form(...),
):
  ignore_duplicate_pair(id_a, id_b)
  return RedirectResponse(
    url="/duplicates?msg=Paire+ignor%C3%A9e",
    status_code=303,
  )


@app.get("/api/contacts")
def list_contacts():
  conn = get_db_connection()
  with conn.cursor() as cur:
    cur.execute("""
            SELECT id, name, email, instagram_handle
            FROM contacts
            ORDER BY name ASC NULLS LAST, email ASC NULLS LAST, id ASC
            """)
    rows = cur.fetchall()

  return [
    {
      "id": r["id"],
      "name": r["name"] or "",
      "email": r["email"] or "",
      "instagram": r["instagram_handle"] or "",
    }
    for r in rows
  ]


@app.get("/api/contacts/{contact_id}/summaries")
def get_contact_thread_summaries(contact_id: int):
  conn = get_db_connection()
  with conn.cursor() as cur:
    cur.execute(
      """
            SELECT
                id,
                thread_key,
                summary,
                categories,
                message_count,
                last_message_at,
                updated_at
            FROM threads
            WHERE contact_id = %s
            ORDER BY last_message_at DESC NULLS LAST, id DESC
            """,
      (contact_id,),
    )
    rows = cur.fetchall()

  return [
    {
      "id": r["id"],
      "thread_key": r["thread_key"],
      "summary": r["summary"],
      "categories": r["categories"] or [],
      "message_count": r["message_count"],
      "last_message_at": r["last_message_at"].isoformat() if r["last_message_at"] else None,
      "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
    }
    for r in rows
  ]


@app.get("/contacts", response_class=HTMLResponse)
async def contacts_page(msg: str | None = None):
  template_path = STATIC_DIR / "contact_list.html"
  raw_html = template_path.read_text(encoding="utf-8")

  return HTMLResponse(content=raw_html)


class FollowUpTarget(BaseModel):
  contact_id: int
  thread_key: str


class SnoozeRequest(BaseModel):
  contact_id: int
  thread_key: str
  days: int = 7


def _renderFollowupsHtml() -> str:
  dup_count = len(find_duplicate_candidates(limit=30))
  fu_count = followup_tool.countFollowUpsToDo()
  raw_html = (STATIC_DIR / "followups.html").read_text(encoding="utf-8")
  return raw_html.replace("__DUPLICATE_COUNT__", str(dup_count)).replace(
    "__FOLLOWUP_COUNT__", str(fu_count)
  )


@app.get("/followups", response_class=HTMLResponse)
async def followups_page():
  return HTMLResponse(content=_renderFollowupsHtml())


@app.post("/api/followups/ignore")
def api_ignore_followup(req: FollowUpTarget):
  followup_tool.ignoreFollowUp(req.contact_id, req.thread_key)
  return {"status": "ok"}


@app.post("/api/followups/snooze")
def api_snooze_followup(req: SnoozeRequest):
  if req.days not in (7, 30):
    raise HTTPException(status_code=400, detail="Durée de report invalide (7 ou 30 jours).")
  until = followup_tool.snoozeFollowUp(req.contact_id, req.thread_key, days=req.days)
  return {"status": "ok", "snoozed_until": until.isoformat()}


@app.post("/api/followups/draft-email")
def api_draft_followup_email(req: FollowUpTarget):
  conn = get_db_connection()
  with conn.cursor() as cur:
    cur.execute(
      """
        SELECT
            f.reason,
            f.suggested_action,
            c.name AS contact_name,
            c.email AS contact_email,
            t.summary
        FROM followup f
        JOIN contacts c ON c.id = f.contact_id
        LEFT JOIN threads t
          ON t.contact_id = f.contact_id
         AND t.thread_key = f.thread_key
        WHERE f.contact_id = %s AND f.thread_key = %s
        """,
      (req.contact_id, req.thread_key),
    )
    row = cur.fetchone()

  if not row:
    raise HTTPException(status_code=404, detail="Relance introuvable.")

  contact_name = row["contact_name"] or "Bonjour"
  reason = row["reason"] or ""
  suggested_action = row["suggested_action"] or ""
  summary = row["summary"] or ""

  messages = [
    {
      "role": "system",
      "content": (
        "Tu rédiges un brouillon d'email de relance court, naturel et professionnel en français. "
        "Réponds UNIQUEMENT par un objet JSON valide sans markdown : "
        '{"subject": "string", "body": "string"}'
      ),
    },
    {
      "role": "user",
      "content": (
        f"Destinataire : {contact_name}\n"
        f"Contexte / résumé du thread :\n{summary}\n\n"
        f"Raison de la relance : {reason}\n"
        f"Piste suggérée : {suggested_action}"
      ),
    },
  ]

  try:
    response, _model = mail_llm.complete(
      messages=messages,
      temperature=0.4,
      timeout=30,
      context_label=f"draft_mail contact_id={req.contact_id} thread={req.thread_key}",
    )
    raw = (response.choices[0].message.content or "").strip()
    cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    data = json.loads(cleaned)
    return {
      "subject": (data.get("subject") or "Suite à notre échange").strip(),
      "body": (data.get("body") or "").strip(),
    }
  except Exception as exc:
    raise HTTPException(status_code=500, detail=f"Échec génération mail : {exc}") from exc


@app.get("/api/followups")
def api_list_followups():
  items = followup_tool.listFollowUpsToDo()
  return [
    {
      "id": r["id"],
      "contact_id": r["contact_id"],
      "thread_key": r["thread_key"],
      "contact_name": r.get("contact_name") or "",
      "contact_email": r.get("contact_email") or "",
      "contact_instagram": r.get("contact_instagram") or "",
      "categories": r.get("categories") or [],
      "last_message_at": (r["last_message_at"].isoformat() if r.get("last_message_at") else None),
      "reason": r.get("reason") or "",
      "suggested_action": r.get("suggested_action") or "",
      "summary": r.get("summary") or "",
    }
    for r in items
  ]


@app.get("/api/stats")
def api_stats():
  followups = followup_tool.listFollowUpsToDo()
  # Adapte cette ligne avec ta fonction qui compte les doublons :
  duplicates_count = len(find_duplicate_candidates(limit=30))
  return {
    "followups": len(followups),
    "duplicates": duplicates_count,
  }


import re

LOG_DIR = Path("/opt/plumes-crm/logs")  # adapte le chemin selon ton serveur

LOG_FILES = {
  "gmail": LOG_DIR / "gmail.log",
  "summ": LOG_DIR / "summ.log",
  "followup": LOG_DIR / "followup.log",
}

TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3})")
KV_RE = re.compile(r"([a-zA-Z0-9_]+)=([^\s|]+)")


def parse_last_run(path: Path, marker: str) -> dict:
  if not path.exists():
    return {
      "exists": False,
      "timestamp": None,
      "metrics": {},
      "raw": "Fichier introuvable",
    }

  lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
  candidates = [line for line in reversed(lines) if marker in line]
  chosen = candidates[0] if candidates else next((l for l in reversed(lines) if l.strip()), "")

  ts_match = TS_RE.match(chosen)
  timestamp = ts_match.group(1) if ts_match else None
  metrics = dict(KV_RE.findall(chosen))

  return {
    "exists": True,
    "timestamp": timestamp,
    "metrics": metrics,
    "raw": chosen,
  }


@app.get("/api/admin/sync-status")
def api_admin_sync_status():
  return {
    "gmail": parse_last_run(LOG_FILES["gmail"], "Bilan synchro gmail"),
    "summ": parse_last_run(LOG_FILES["summ"], "Bilan résumés"),
    "followup": parse_last_run(LOG_FILES["followup"], "Run terminé"),
  }
