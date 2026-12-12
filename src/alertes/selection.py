"""Sélection des lignes d'une vue apparues ou modifiées depuis la dernière alerte.

Une ligne est « nouvelle » si son `ajoute_le` tombe dans la fenêtre
`]repère, borne]`, « modifiée » si seul son `modification_ajoutee_le` y tombe.
Le repère est un horodatage pris dans les données (et non l'heure du passage) :
une ligne horodatée avant un passage mais publiée après ne peut pas être
perdue.

Les horodatages circulent en chaînes ISO 8601 UTC. Les valeurs TIMESTAMPTZ
sont lues via Polars : `fetchone()` exigerait `pytz`, absent du venv.
"""

import json
from dataclasses import dataclass
from datetime import date, timezone

import polars as pl

from src import db
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS, JeuDeDonnees
from src.utils.query_ast import ast_from_dict, ast_to_sql

QUOTIDIENNE = "quotidienne"
HEBDOMADAIRE = "hebdomadaire"
LIMITE_LIGNES = 30

_COLONNES_ACHETEUR = [
    "acheteur_id",
    "acheteur_nom",
    "acheteur_departement_code",
    "lieuExecution_code",
]
_COLONNES = {
    ATTRIBUTIONS.cle: [
        "objet",
        *_COLONNES_ACHETEUR,
        "montant_rationalise",
        "dateNotification",
    ],
    APPELS_DOFFRES.cle: [
        "uid",
        "urlAvis",
        "objet",
        "lotId",
        "lotIntitule",
        *_COLONNES_ACHETEUR,
        "codeCPV",
        "dateLimiteReponse",
        "montantEstime",
        "datePublicationInitiale",
    ],
}


class VueIllisible(ValueError):
    """Vue dont la requête n'est pas un AST JSON (format pré-migration)."""


@dataclass(frozen=True)
class Selection:
    nombre: int  # unités distinctes (marchés, avis), au-delà de LIMITE_LIGNES
    lignes: pl.DataFrame  # au plus LIMITE_LIGNES


def est_due(frequence: str, jour: date) -> bool:
    if frequence == QUOTIDIENNE:
        return jour.weekday() < 5
    if frequence == HEBDOMADAIRE:
        return jour.weekday() == 0
    return False


def repere_actuel(jeu: JeuDeDonnees) -> str | None:
    """Horodatage d'ingestion le plus récent du jeu, en ISO UTC."""
    # DuckDB 2.0 : .pl() n'existe plus sur execute() -> API relation (sql).
    valeur = (
        db.get_cursor()
        .sql(
            "SELECT max(greatest(ajoute_le, modification_ajoutee_le)) AS r "
            f"FROM {jeu.table}"
        )
        .pl()
        .item()
    )
    return valeur.astimezone(timezone.utc).isoformat() if valeur else None


def _filtre_vue(jeu: JeuDeDonnees, query: str) -> tuple[str, list]:
    try:
        ast = ast_from_dict(json.loads(query).get("ast"))
    except (json.JSONDecodeError, TypeError, AttributeError, KeyError) as exc:
        raise VueIllisible(str(exc)) from exc
    # Seuls les abonnés reçoivent des alertes : opérateurs booléens permis.
    return ast_to_sql(ast, jeu.schema, operateurs=True)


def _lignes(jeu: JeuDeDonnees, where: str, params: list) -> pl.DataFrame:
    colonnes = _COLONNES[jeu.cle]
    if jeu is ATTRIBUTIONS:
        # Une ligne par titulaire dans la table : une ligne par marché ici.
        agregats = ", ".join(f'any_value("{c}") AS "{c}"' for c in colonnes)
        source = (
            f"SELECT uid, {agregats}, list({{'id': titulaire_id, "
            "'nom': titulaire_nom, 'dep': titulaire_departement_code} "
            "ORDER BY titulaire_nom) AS titulaires "
            f"FROM {jeu.table} WHERE {where} GROUP BY uid"
        )
    else:
        selection = ", ".join(f'"{c}"' for c in colonnes)
        source = f"SELECT {selection} FROM {jeu.table} WHERE {where}"
    sql = f"SELECT * FROM ({source}) ORDER BY {jeu.tri_defaut} LIMIT {LIMITE_LIGNES}"
    # DuckDB 2.0 : .pl() n'existe plus sur execute() -> API relation (sql).
    return db.get_cursor().sql(sql, params=params).pl()


def _selection(jeu: JeuDeDonnees, where: str, params: list) -> Selection:
    return Selection(
        nombre=db.count_unique_marches(jeu, where, params),
        lignes=_lignes(jeu, where, params),
    )


def selectionner(
    jeu: JeuDeDonnees, query: str, repere: str, borne: str
) -> tuple[Selection, Selection]:
    """(nouveaux, modifiés) de la vue dans la fenêtre `]repere, borne]`."""
    filtre, params = _filtre_vue(jeu, query)
    ts = "CAST(? AS TIMESTAMPTZ)"
    nouveaux = f"({filtre}) AND ajoute_le > {ts} AND ajoute_le <= {ts}"
    modifies = (
        f"({filtre}) AND modification_ajoutee_le > {ts} "
        f"AND modification_ajoutee_le <= {ts} AND ajoute_le <= {ts}"
    )
    return (
        _selection(jeu, nouveaux, [*params, repere, borne]),
        _selection(jeu, modifies, [*params, repere, borne, repere]),
    )
