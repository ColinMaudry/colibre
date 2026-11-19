"""#150 : la recherche d'organismes (accueil `/recherche`, MCP) est insensible
à la casse et aux accents, sur des noms en casse normale accentuée — le format
désormais en production.

`build_org_frame` est exécutée pour de vrai contre une table `attributions`
synthétique : c'est elle qui précalcule la colonne de recherche.
"""

import polars as pl
import pytest

import src.utils.data as data
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS
from src.utils.search import search_org
from src.utils.text_normalization import champs_recherches


@pytest.fixture
def con_decp():
    """Tables `attributions` (deux organismes de Nîmes, une autre métropole,
    un nom avec trait d'union) et `appels_doffres` (vide) synthétiques.

    Les tables portent toutes les colonnes `acheteur_*` des schémas réels, car
    `build_org_frame` les lit dans `ATTRIBUTIONS.schema` et
    `APPELS_DOFFRES.schema` ; seules celles que cherche `search_org` sont
    renseignées."""
    import duckdb

    colonnes = [c for c in ATTRIBUTIONS.schema.names() if c.startswith("acheteur_")]
    renseignees = champs_recherches("acheteur")
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE attributions ("
        + ", ".join(f'"{c}" VARCHAR' for c in colonnes)
        + ")"
    )
    colonnes_ao = [
        c for c in APPELS_DOFFRES.schema.names() if c.startswith("acheteur_")
    ]
    con.execute(
        "CREATE TABLE appels_doffres ("
        + ", ".join(f'"{c}" VARCHAR' for c in colonnes_ao)
        + ', "sourceDataset" VARCHAR, id VARCHAR, statut VARCHAR)'
    )
    con.executemany(
        f"INSERT INTO attributions ({', '.join(renseignees)}) VALUES (?, ?, ?, ?, ?)",
        [
            ("210540000001", "Mairie de Nîmes", "Gard", "30", "Nîmes"),
            ("210540000002", "Nîmes Métropole", "Gard", "30", "Nîmes"),
            ("330000000001", "Bordeaux Métropole", "Gironde", "33", "Bordeaux"),
            (
                "421000000001",
                "Commune de Saint-Étienne",
                "Loire",
                "42",
                "Saint-Étienne",
            ),
        ],
    )
    return con


@pytest.fixture
def frame_acheteurs(con_decp, monkeypatch):
    monkeypatch.setattr(data, "get_cursor", lambda: con_decp.cursor())
    return data.build_org_frame("acheteur")


@pytest.mark.parametrize(
    ("saisie", "ids_attendus"),
    [
        ("nimes", ["210540000001", "210540000002"]),
        ("Nîmes", ["210540000001", "210540000002"]),
        ("NIMES", ["210540000001", "210540000002"]),
        ("mairie de nîmes", ["210540000001"]),
        ("nîmes métropole", ["210540000002"]),
    ],
)
def test_retrouve_les_organismes_de_nimes(frame_acheteurs, saisie, ids_attendus):
    resultats = search_org(frame_acheteurs, saisie, "acheteur")

    # `add_links` enveloppe les colonnes de HTML : on teste les identifiants
    # par sous-chaînes.
    ids = " ".join(resultats["acheteur_id"])
    assert resultats.height == len(ids_attendus)
    assert all(id_attendu in ids for id_attendu in ids_attendus)


def test_nom_et_departement_doivent_tous_matcher(frame_acheteurs):
    assert search_org(frame_acheteurs, "nimes gard", "acheteur").height == 2
    # Bordeaux est en Gironde : le département ne matche pas.
    assert search_org(frame_acheteurs, "nimes gironde", "acheteur").height == 0


def test_trait_d_union_equivalent_aux_espaces(frame_acheteurs):
    assert search_org(frame_acheteurs, "saint-etienne", "acheteur").height == 1
    assert search_org(frame_acheteurs, "saint etienne", "acheteur").height == 1


def test_saisie_avec_metacaractere_regex_ne_leve_pas(frame_acheteurs):
    """La correspondance est littérale : une saisie contenant `(`, `*`…
    n'est pas une expression régulière."""
    assert search_org(frame_acheteurs, "a(b", "acheteur").height == 0


def test_aucun_resultat(frame_acheteurs):
    assert search_org(frame_acheteurs, "absent", "acheteur").height == 0


@pytest.mark.parametrize("saisie", ["-", "--", " - ", "", "   "])
def test_saisie_sans_jeton_ne_retourne_rien(frame_acheteurs, saisie):
    """Sans jeton à chercher (vide, ou seulement traits d'union et espaces),
    aucun résultat, avec les colonnes d'un résultat normal."""
    resultats = search_org(frame_acheteurs, saisie, "acheteur")

    assert resultats.height == 0
    assert resultats.columns == search_org(frame_acheteurs, "nimes", "acheteur").columns


def test_colonne_de_recherche_absente_du_resultat(frame_acheteurs):
    from src.utils.text_normalization import COLONNE_RECHERCHE

    resultats = search_org(frame_acheteurs, "nimes", "acheteur")

    assert COLONNE_RECHERCHE not in resultats.columns


def test_recherche_n_affiche_pas_les_identifiants(frame_acheteurs):
    """Les identifiants restent dans les données (les callbacks les lisent)
    mais ne sont pas des colonnes de la grille de résultats."""
    import src.app  # noqa: F401  # instancie Dash avant l'import de la page
    from src.pages.recherche import _result_column_defs

    for org_type in ("acheteur", "titulaire"):
        resultats = pl.DataFrame(
            {
                f"{org_type}_id": ["1"],
                f"{org_type}_nom": ["X"],
                "Département": ["Gard (30)"],
                "Attributions": [1],
            }
        )
        champs = [d["field"] for d in _result_column_defs(resultats)]
        assert "acheteur_id" not in champs
        assert "titulaire_id" not in champs
        assert f"{org_type}_nom" in champs

    resultats = search_org(frame_acheteurs, "nimes", "acheteur")
    assert "acheteur_id" in resultats.columns
