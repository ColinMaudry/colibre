"""#152 : `build_org_frame("acheteur")` fusionne les acheteurs des attributions
et des appels d'offres, une ligne par `acheteur_id`.

Les deux premiers tests lisent la base de test partagée (tests/conftest.py) ;
les suivants exécutent `build_org_frame` contre des tables synthétiques, pour
des cas absents du jeu partagé.
"""

import duckdb
import polars as pl
import pytest

import src.utils.data as data
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS
from src.utils.data import DF_ACHETEURS, build_org_frame
from src.utils.search import search_org


def test_fusion_acheteurs():
    df = build_org_frame("acheteur")
    assert df.filter(pl.col("acheteur_id") == "123").height == 1
    r123 = df.filter(pl.col("acheteur_id") == "123").row(0, named=True)
    assert (r123["Attributions"], r123["Appels d'offres"]) == (
        1,
        1,
    )  # 2 lots, 1 AO ouvert
    r999 = df.filter(pl.col("acheteur_id") == "999").row(0, named=True)
    assert (r999["Attributions"], r999["Appels d'offres"]) == (0, 1)
    assert r999["acheteur_nom"] == "[Inconnu de l'INSEE (999)]"
    assert r999["acheteur_commune_nom"] == "Rennes"
    assert df.filter(pl.col("acheteur_id").is_null()).height == 0


def test_titulaires_colonne_attributions():
    df = build_org_frame("titulaire")
    assert "Attributions" in df.columns
    assert "Marchés" not in df.columns
    assert "Appels d'offres" not in df.columns


def test_recherche_triee_par_attributions():
    res = search_org(DF_ACHETEURS, "paris", "acheteur")  # 123 (Paris)
    assert res.columns[-2:] == ["Attributions", "Appels d'offres"]
    res = search_org(DF_ACHETEURS, "acheteur", "acheteur")
    assert res["Attributions"].to_list() == sorted(
        res["Attributions"].to_list(), reverse=True
    )


@pytest.fixture
def frame_synthetique(monkeypatch):
    """Acheteur 123 présent sous deux graphies dans les attributions, avec
    un AO ouvert de deux lots et un AO clos ; acheteur 456 présent seulement
    dans les attributions."""
    con = duckdb.connect(":memory:")
    cols_a = [c for c in ATTRIBUTIONS.schema.names() if c.startswith("acheteur_")]
    cols_o = [c for c in APPELS_DOFFRES.schema.names() if c.startswith("acheteur_")]
    con.execute(
        "CREATE TABLE attributions ("
        + ", ".join(f'"{c}" VARCHAR' for c in cols_a)
        + ")"
    )
    con.execute(
        "CREATE TABLE appels_doffres ("
        + ", ".join(f'"{c}" VARCHAR' for c in cols_o + ["sourceDataset", "id"])
        + ", statut VARCHAR)"
    )
    con.executemany(
        "INSERT INTO attributions (acheteur_id, acheteur_nom, acheteur_commune_nom) "
        "VALUES (?, ?, ?)",
        [
            ("123", "Mairie de Lyon", "Lyon"),
            ("123", "MAIRIE DE LYON", "Lyon"),
            ("456", "Mairie de Brest", "Brest"),
        ],
    )
    con.executemany(
        "INSERT INTO appels_doffres "
        '(acheteur_id, acheteur_nom, "sourceDataset", id, statut) '
        "VALUES (?, ?, ?, ?, ?)",
        [
            ("123", "Ville de Lyon", "boamp", "1", "ouvert"),
            ("123", "Ville de Lyon", "boamp", "1", "ouvert"),  # 2e lot
            ("123", "Ville de Lyon", "boamp", "2", "clos"),
        ],
    )
    monkeypatch.setattr(data, "get_cursor", lambda: con.cursor())
    return data.build_org_frame("acheteur")


def test_deux_graphies_une_seule_ligne(frame_synthetique):
    lignes = frame_synthetique.filter(pl.col("acheteur_id") == "123")
    assert lignes.height == 1
    r = lignes.row(0, named=True)
    assert (r["Attributions"], r["Appels d'offres"]) == (2, 1)
    # La valeur des attributions prime sur celle des AO.
    assert r["acheteur_nom"] in ("Mairie de Lyon", "MAIRIE DE LYON")


def test_recherche_ne_double_pas_les_appels_doffres(frame_synthetique):
    res = search_org(frame_synthetique, "lyon", "acheteur")
    assert res.height == 1
    assert (res["Attributions"].item(), res["Appels d'offres"].item()) == (2, 1)


def test_acheteur_sans_appel_doffres(frame_synthetique):
    r = frame_synthetique.filter(pl.col("acheteur_id") == "456").row(0, named=True)
    assert (r["Attributions"], r["Appels d'offres"]) == (1, 0)
