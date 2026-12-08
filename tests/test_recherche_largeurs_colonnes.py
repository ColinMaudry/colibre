"""Largeurs des colonnes des grilles de résultats de recherche.

Les deux grilles (acheteurs et titulaires) sont construites par la même
fonction : les largeurs doivent s'appliquer aux deux, par position de colonne,
quel que soit le préfixe du nom.

La colonne de nom a une largeur minimale (`minWidth`) et une largeur max
(`maxWidth` = min + 100 %, avec `flex`) : elle s'étire si la grille a plus de
place. Les autres colonnes ont une largeur fixe (`width`).

Ces tests vérifient le câblage, pas les valeurs : les largeurs sont un réglage
visuel que l'on ajuste à l'œil, et les figer ici ferait échouer la suite à
chaque retouche. Ils lisent donc `_RESULT_COLUMN_WIDTHS` et contrôlent que
chaque colonne reçoit bien la sienne.
"""

import polars as pl
import pytest

import src.app  # noqa: F401  # instancie Dash avant l'import de la page
from src.pages.recherche import (
    _FACTEUR_MAX_NOM,
    _RESULT_COLUMN_WIDTHS,
    _result_column_defs,
)


def _resultats(org_type: str) -> pl.DataFrame:
    """Colonnes renvoyées par `search_org`, dans leur ordre d'affichage."""
    colonnes = {
        f"{org_type}_id": ["12345678900011"],
        f"{org_type}_nom": ["ORGANISATION 1"],
        "Département": ["Paris (75)"],
        "Attributions": [12],
    }
    if org_type == "acheteur":
        colonnes["Appels d'offres"] = [3]
    return pl.DataFrame(colonnes)


@pytest.mark.parametrize("org_type", ["acheteur", "titulaire"])
def test_colonne_nom_a_une_largeur_min_max_et_du_flex(org_type):
    """La colonne de nom s'étire entre min et min + 100 % si la place manque."""
    defs = {d["field"]: d for d in _result_column_defs(_resultats(org_type))}
    nom = defs[f"{org_type}_nom"]

    assert nom["minWidth"] == _RESULT_COLUMN_WIDTHS["_nom"]
    assert nom["maxWidth"] == _FACTEUR_MAX_NOM * _RESULT_COLUMN_WIDTHS["_nom"]
    assert nom["flex"] == 1
    assert "width" not in nom


@pytest.mark.parametrize("org_type", ["acheteur", "titulaire"])
def test_les_autres_colonnes_ont_une_largeur_fixe(org_type):
    defs = {d["field"]: d for d in _result_column_defs(_resultats(org_type))}

    assert defs["Département"]["width"] == _RESULT_COLUMN_WIDTHS["Département"]
    assert defs["Attributions"]["width"] == _RESULT_COLUMN_WIDTHS["Attributions"]
    if org_type == "acheteur":
        assert (
            defs["Appels d'offres"]["width"] == _RESULT_COLUMN_WIDTHS["Appels d'offres"]
        )
    for d in defs.values():
        if d["field"].endswith("_nom"):
            continue
        assert "flex" not in d and "minWidth" not in d and "maxWidth" not in d


@pytest.mark.parametrize("org_type", ["acheteur", "titulaire"])
def test_aucune_colonne_sans_borne_de_largeur(org_type):
    """Une colonne oubliée s'étirerait sans limite ou resterait étroite."""
    defs = _result_column_defs(_resultats(org_type))

    sans_borne = [
        d["field"]
        for d in defs
        if not ("width" in d or ("minWidth" in d and "maxWidth" in d))
    ]
    assert sans_borne == []


def test_les_largeurs_sont_des_entiers_positifs():
    """Garde-fou sur le réglage lui-même : une valeur nulle ou négative
    ferait disparaître une colonne sans que rien d'autre ne le signale."""
    assert all(
        isinstance(largeur, int) and largeur > 0
        for largeur in _RESULT_COLUMN_WIDTHS.values()
    )
    assert isinstance(_FACTEUR_MAX_NOM, (int, float)) and _FACTEUR_MAX_NOM > 1


def test_colonne_inconnue_reste_sans_largeur_imposee():
    """Une colonne hors des quatre attendues ne doit hériter ni d'une largeur
    fixe ni d'un flex : elle garde le comportement par défaut d'AG Grid."""
    defs = {
        d["field"]: d
        for d in _result_column_defs(pl.DataFrame({"colonne_inattendue": ["x"]}))
    }
    d = defs["colonne_inattendue"]

    assert "width" not in d and "minWidth" not in d and "maxWidth" not in d
    assert "flex" not in d
