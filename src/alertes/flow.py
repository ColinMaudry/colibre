"""Flow Prefect des alertes de vues, lancé chaque matin ouvré par le workpool
`colibre` (voir `deployment.py`).

Le worker exécute ce fichier depuis le dossier de l'app : le `.env` y est lu
avant tout import `src.*`, car plusieurs modules lisent l'environnement à
l'import (chemins des bases, domaine, abonnements).
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from prefect import flow, get_run_logger

load_dotenv()


@flow(name="colibre-alertes-vues")
def alertes_vues(jour: date | None = None) -> None:
    """`jour` (heure de Paris par défaut) permet de forcer un lundi depuis
    l'interface Prefect."""
    from src.alertes.execution import executer_alertes
    from src.auth.mailer import init_mailer

    logger = get_run_logger()
    jour = jour or datetime.now(ZoneInfo("Europe/Paris")).date()
    init_mailer()
    rapport = executer_alertes(jour)
    logger.info(
        "Alertes du %s : %d envoyée(s), %d ignorée(s), %d en échec",
        jour.isoformat(),
        len(rapport.envoyees),
        len(rapport.ignorees),
        len(rapport.echecs),
    )
    for view_id, erreur in rapport.echecs:
        logger.error("Vue %s : %s", view_id, erreur)
    if rapport.echecs:
        raise RuntimeError(f"{len(rapport.echecs)} alerte(s) en échec")
