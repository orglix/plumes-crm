import litellm
import logging
import os
import re
import time

DEFAULT_MODEL = os.getenv("CRM_LLM_MODEL", "")
FALLBACK_MODELS = ["groq/openai/gpt-oss-20b",
                   "groq/qwen/qwen3.8-27b"]


logger = logging.getLogger(__name__)

# Réduit le bruit des loggers verbeux
logging.getLogger("asyncio").setLevel(logging.WARNING)
logging.getLogger("LiteLLM").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


# Désactive les messages d'aide / verbose de LiteLLM si supporté
litellm.set_verbose = False
litellm.suppress_debug_info = True
os.environ.setdefault("LITELLM_LOG", "ERROR")


MAX_PROMPT_CHARS = 7_000  # ~3 100 tokens estimés, laisse de la marge sous 7 000 ITPM
MAX_SINGLE_MSG_CHARS = 5_500  # ~2 100 tokens max par morceau de message


class AllModelsTPDExhausted(Exception):
  """Levée lorsque tous les modèles (principal + fallbacks) ont atteint leur limite TPD."""


class LLMCaller:

  def __init__(
      self,
      primary_model: str = DEFAULT_MODEL,
      fallback_models: list[str] | None = None,
      tpm_pause: float = 35.0,
      max_tpm_retries: int = 2,
      tpd_cooldown: float = 3.0,
  ):
    self.models = [primary_model, *(fallback_models or FALLBACK_MODELS)]
    self.tpm_pause = tpm_pause
    self.max_tpm_retries = max_tpm_retries
    self.tpd_cooldown = tpd_cooldown
    self.tpd_exhausted: set[str] = set()


  def formatQuotaDetails(self, err_msg: str) -> str:
    # Extrait Limit / Used / Requested / retry_in depuis la réponse Groq
    parts = []
    for key in ("Limit", "Used", "Requested"):
      m = re.search(rf"\b{key}\s+(\d+)", err_msg)
      if m:
        parts.append(f"{key}={m.group(1)}")

    m_retry = re.search(r"try again in\s+([^\s.]+s)", err_msg, re.IGNORECASE)
    if m_retry:
      parts.append(f"retry_in={m_retry.group(1)}")

    return ", ".join(parts) if parts else err_msg.splitlines()[0][:180]

  def parseRetryFromErrorMessage(self, err_msg: str, default: float = 0.0) -> float:
    # Exemple Groq : "Please try again in 4m11.856s." ou "Please try again in 12.5s."
    m = re.search(r"try again in\s+(?:(\d+)m)?([\d.]+)s", err_msg, re.IGNORECASE)
    if not m:
      return default
    minutes = float(m.group(1) or 0)
    seconds = float(m.group(2) or 0)
    return minutes * 60.0 + seconds

  def parseErrorMessage(self, err_msg: str):
    lower = err_msg.lower()
    if "tokens per day" in lower or "(tpd)" in lower or " per day " in lower:
      return True, False
    else:
      if "request too large" in lower or "reduce your message size" in lower:
        return False, True
      else:
        m = re.search(r"\bRequested\s+(\d+).*\bLimit\s+(\d+)", err_msg)
        if m and int(m.group(1)) > int(m.group(2)):
          return False, True
        return False, False

  def complete(
      self, messages: list[dict], temperature: float = 0.2, timeout: int = 30, context_label: str = ""
  ):
    if len(self.tpd_exhausted) >= len(self.models):
      raise AllModelsTPDExhausted(
          "Tous les modèles (principal et fallbacks) ont atteint leur quota TPD."
      )
    ctx = f"[{context_label}] " if context_label else ""
    last_err: Exception | None = None
    too_large_request = False
    for model in self.models:
      if model in self.tpd_exhausted:
        continue
      if too_large_request: # XXX to be remove later when logic is handled by caller
        break
      tpm_attempts = 0
      while True:
        logger.info("%sAppel LLM -> modèle=%s", ctx, model)
        try:
          return litellm.completion(
              model=model,
              messages=messages,
              temperature=temperature,
              timeout=timeout,
              num_retries=0,
              tool_choice="none",
          ), model
        except litellm.RateLimitError as exc:
          last_err = exc
          err_msg = str(exc)
          quota_info = self.formatQuotaDetails(err_msg)
          tpd_limit, too_large = self.parseErrorMessage(err_msg)
          if too_large:
            # Caller screw up the split
            # XXX this logic is thread specific and should be handled by the caller
            # raising a specific error should be better
            too_large_request = True
            logger.warning(
              "%sRequête trop large sur %s (%s)", # passe au thread suivant
              ctx,
              model,
              quota_info
            )
            break
          elif tpd_limit:
            logger.warning(
                "%sQuota TPD épuisé sur %s (%s) -> bascule vers fallback"
                " suivant.",
                ctx,
                model,
                quota_info,
            )

            self.tpd_exhausted.add(model)
            if self.tpd_cooldown > 0:
              time.sleep(self.tpd_cooldown)
            break
          # XXX must be in else format here to prevent defaulting
          # on TPM error although it was not checked
          tpm_attempts += 1
          if tpm_attempts > self.max_tpm_retries:
            logger.error(
                "%sTPM toujours atteint sur %s après %d tentatives (%s) ->"
                " essai du modèle suivant.",
                ctx,
                model,
                self.max_tpm_retries,
                quota_info,
            )
            break

          parsed_wait = self.parseRetryFromErrorMessage(
              err_msg, default=self.tpm_pause
          )
          wait_s = round(min(parsed_wait + 1.0, 65.0), 1)
          logger.warning(
              "%sRate limit TPM sur %s (%s) -> pause de %.1fs (%d/%d)...",
              ctx,
              model,
              quota_info,
              wait_s,
              tpm_attempts,
              self.max_tpm_retries,
          )
          time.sleep(wait_s)


      if len(self.tpd_exhausted) >= len(self.models):
        raise AllModelsTPDExhausted(
            "Tous les modèles (principal et fallbacks) ont atteint leur quota"
            " TPD."
        )

    raise last_err or RuntimeError(
        "Échec de l'appel LLM sur tous les modèles disponibles."
    )



  def callCompleteWithPacing(
      self,
      prompt: str,
      ctx: str,
      min_interval_sec: float,
      last_llm_call_at: float | None,
  ) -> tuple[str, float]:
    # XXX maybe add kw args
    if min_interval_sec > 0 and last_llm_call_at is not None:
      elapsed = time.monotonic() - last_llm_call_at
      if elapsed < min_interval_sec:
        time.sleep(min_interval_sec - elapsed)
    call_ts = time.monotonic()
    out = self.complete(prompt, ctx=ctx)
    return out, call_ts
