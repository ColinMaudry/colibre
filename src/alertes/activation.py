"""Activation, changement et désactivation d'une alerte depuis /compte/vues."""

from src.alertes.selection import repere_actuel
from src.datasets import jeu_depuis_table_vues
from src.saved_views import db as vues_db


def changer_alerte(view_id: int, user_id: int, frequence: str | None) -> None:
    """`frequence` à `None` désactive. À l'activation, le repère prend le plus
    récent horodatage des données : l'historique de la vue n'est pas envoyé.
    Un changement de fréquence garde le repère, pour ne rien perdre ni
    renvoyer."""
    vue = vues_db.get(view_id, user_id)
    if vue is None:
        return
    if frequence is None:
        vues_db.set_alerte(view_id, user_id, None, None)
        return
    if vue["alerte_frequence"] is None:
        jeu = jeu_depuis_table_vues(vue["table_name"])
        repere = repere_actuel(jeu) if jeu else None
    else:
        repere = vue["alerte_repere"]
    vues_db.set_alerte(view_id, user_id, frequence, repere)
