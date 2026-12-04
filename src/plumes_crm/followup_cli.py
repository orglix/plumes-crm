import logging
import sys

from plumes_crm.followuptool import FollowUpTool
from plumes_crm.llm import AllModelsTPDExhausted


def main() -> int:
  logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
  )
  tool = FollowUpTool()
  try:
    stats = tool.runEvaluation()
  except AllModelsTPDExhausted as exc:
    logging.warning("Arrêt anticipé : %s", exc)
    return 2

  logging.info(
    "Run terminé — evalues=%s a_relancer=%s sans_relance=%s erreurs=%s",
    stats["evaluated"],
    stats["to_follow_up"],
    stats["no_followup"],
    stats["errors"],
  )
  if stats["errors"] > 0:
    return 1

  return 0


if __name__ == "__main__":
  sys.exit(main())
