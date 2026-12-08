"""Exécution des alertes du jour, sans dépendance à Prefect.

Pour chaque alerte due, on envoie les lignes de la vue nouvelles ou modifiées
depuis son repère, puis on avance le repère au plus récent horodatage
d'ingestion du jeu. Le repère n'avance qu'après un envoi réussi : une alerte
en échec est retentée au passage suivant, sans perte.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from src.alertes.rendu import rendre_alerte
from src.alertes.selection import (
    VueIllisible,
    est_due,
    repere_actuel,
    selectionner,
)
from src.auth.mailer import send_html
from src.datasets import jeu_depuis_table_vues
from src.saved_views import db as vues_db
from src.subscriptions.db import has_access
from src.utils import TOUS_ABONNES, logger


@dataclass
class Rapport:
    envoyees: list[int] = field(default_factory=list)
    ignorees: list[int] = field(default_factory=list)
    echecs: list[tuple[int, str]] = field(default_factory=list)


def _a_acces(user_id: int) -> bool:
    return TOUS_ABONNES or has_access(user_id)


def executer_alertes(
    jour: date, envoyer: Callable[[str, str, str, str], None] = send_html
) -> Rapport:
    rapport = Rapport()
    reperes: dict[str, str | None] = {}  # repère actuel, une requête par jeu
    for alerte in vues_db.list_alertes():
        view_id = alerte["id"]
        if not est_due(alerte["alerte_frequence"], jour):
            continue
        jeu = jeu_depuis_table_vues(alerte["table_name"])
        if (
            jeu is None
            or not alerte["email_verified"]
            or not _a_acces(alerte["user_id"])
        ):
            rapport.ignorees.append(view_id)
            continue
        try:
            if jeu.cle not in reperes:
                reperes[jeu.cle] = repere_actuel(jeu)
            borne = reperes[jeu.cle]
            repere = alerte["alerte_repere"]
            if borne is None:
                continue
            if repere is None:
                # Activée sur une table vide : on part d'ici.
                vues_db.set_repere(view_id, borne)
                continue
            if datetime.fromisoformat(borne) <= datetime.fromisoformat(repere):
                continue
            nouveaux, modifies = selectionner(jeu, alerte["query"], repere, borne)
            if nouveaux.nombre or modifies.nombre:
                objet, html, texte = rendre_alerte(
                    alerte["name"], alerte["token"], jeu, nouveaux, modifies
                )
                envoyer(alerte["email"], objet, html, texte)
                rapport.envoyees.append(view_id)
            vues_db.set_repere(view_id, borne)
        except VueIllisible:
            logger.warning("Alerte ignorée, vue %s illisible", view_id)
            rapport.ignorees.append(view_id)
        except Exception as exc:
            logger.exception("Alerte en échec pour la vue %s", view_id)
            rapport.echecs.append((view_id, str(exc)))
    return rapport
