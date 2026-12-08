"""Déploiement Prefect des alertes de vues.

    uv run --extra alertes src/alertes/deployment.py

Requiert `PREFECT_API_URL` et `PREFECT_API_AUTH_STRING` (dans le `.env`).
Le code n'est pas cloné : le worker du workpool `colibre`, lancé sur le
serveur de l'app (deploy/colibre-prefect-worker.service), exécute le flow
depuis le dossier de l'app. Un déploiement de l'app met donc le flow à jour
sans relancer ce script.

N'importe aucun module `src.*` : ce script tourne hors du paquet.
"""

from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parents[2]
WORKPOOL = "colibre"

# Avant l'import de prefect, qui lit PREFECT_API_URL à l'import.
load_dotenv(RACINE / ".env")

from prefect import flow, get_client  # noqa: E402
from prefect.client.schemas.actions import WorkPoolCreate  # noqa: E402
from prefect.exceptions import ObjectNotFound  # noqa: E402
from prefect.schedules import Cron  # noqa: E402


def _creer_workpool() -> None:
    with get_client(sync_client=True) as client:
        try:
            client.read_work_pool(WORKPOOL)
        except ObjectNotFound:
            client.create_work_pool(WorkPoolCreate(name=WORKPOOL, type="process"))


if __name__ == "__main__":
    _creer_workpool()
    flow.from_source(
        source=str(RACINE), entrypoint="src/alertes/flow.py:alertes_vues"
    ).deploy(
        name="colibre-alertes-vues",
        work_pool_name=WORKPOOL,
        schedules=[Cron("0 8 * * 1-5", timezone="Europe/Paris")],
    )
