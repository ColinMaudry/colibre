"""/tableau : choix du jeu de données (attributions ⇄ appels d'offres, #152)."""

import json

import pytest
from dash import no_update

import src.app  # noqa: F401  # instancie l'app (et charge .env) avant src.datasets
from src.auth import db as auth_db
from src.saved_views import db as saved_views_db
from src.utils.table import hidden_columns_du_jeu, store_avec_hidden_columns


@pytest.fixture
def users_db_path(monkeypatch, tmp_path):
    from src.auth.db import reset_conn_for_tests

    db_path = tmp_path / "users.test.sqlite"
    monkeypatch.setenv("USERS_DB_PATH", str(db_path))
    reset_conn_for_tests()
    yield db_path
    reset_conn_for_tests()


@pytest.fixture
def vue_ao_token(users_db_path):
    """Vue enregistrée sur le tableau des appels d'offres, filtrée sur statut."""
    from src.datasets import APPELS_DOFFRES
    from src.utils.query_ast import ast_to_dict, filtermodel_to_ast

    auth_db.init_schema()
    saved_views_db.init_schema()
    uid = auth_db.create_user("ao@ex.fr", "hash")
    fm = {"statut": {"filterType": "text", "type": "equals", "filter": "ouvert"}}
    query = json.dumps(
        {
            "ast": ast_to_dict(filtermodel_to_ast(fm, APPELS_DOFFRES.schema)),
            "columnState": [],
        }
    )
    token = saved_views_db.upsert(uid, "tableau-appels-doffres", "AO", query)
    return f"{token}_ao"


@pytest.mark.parametrize(
    "search,local,attendu",
    [
        ("?donnees=appels-doffres", "attributions", "appels-doffres"),
        ("?donnees=n-importe", "appels-doffres", "appels-doffres"),
        ("", None, "attributions"),
        ("?titulaire_id=345&donnees=appels-doffres", "appels-doffres", "attributions"),
        ("?acheteur_id=123&donnees=appels-doffres", None, "appels-doffres"),
    ],
)
def test_resoudre_donnees(tableau_mod, search, local, attendu):
    assert tableau_mod.resoudre_donnees(search, local) == attendu


def test_resoudre_donnees_valeur_locale_inconnue(tableau_mod):
    assert tableau_mod.resoudre_donnees("", "n-importe") == "attributions"


def test_resoudre_donnees_vue_ao(tableau_mod, vue_ao_token):
    assert (
        tableau_mod.resoudre_donnees(f"?vue={vue_ao_token}", "attributions")
        == "appels-doffres"
    )


def test_resoudre_donnees_donnees_prime_sur_la_vue(tableau_mod, vue_ao_token):
    assert (
        tableau_mod.resoudre_donnees(
            f"?vue={vue_ao_token}&donnees=attributions", "appels-doffres"
        )
        == "attributions"
    )


def test_vue_ao_avec_donnees_attributions_non_appliquee(tableau_mod, vue_ao_token):
    resolution = tableau_mod.store_vue_resolution(
        f"?vue={vue_ao_token}&donnees=attributions"
    )
    sorties = tableau_mod.apply_vue_resolution(
        None if resolution is no_update else resolution, None
    )
    filter_model = sorties[0]
    assert filter_model is no_update or "statut" not in (filter_model or {})


def test_vue_ao_appliquee_sur_le_tableau_ao(tableau_mod, vue_ao_token):
    resolution = tableau_mod.store_vue_resolution(f"?vue={vue_ao_token}")
    filter_model, _cs, hidden, _active, _feedback = tableau_mod.apply_vue_resolution(
        resolution, ["objet"]
    )
    assert "statut" in filter_model
    # Colonnes masquées de la vue rangées sous son jeu, celles des
    # attributions (ancien format liste) conservées.
    assert hidden == {"attributions": ["objet"], "appels-doffres": []}


def test_hidden_columns_ancien_format():
    assert hidden_columns_du_jeu(["objet"], "attributions") == ["objet"]
    assert hidden_columns_du_jeu(["objet"], "appels-doffres") is None
    assert store_avec_hidden_columns(["objet"], "appels-doffres", ["statut"]) == {
        "attributions": ["objet"],
        "appels-doffres": ["statut"],
    }


def test_hidden_columns_par_jeu():
    store = {"attributions": ["objet"], "appels-doffres": []}
    assert hidden_columns_du_jeu(store, "appels-doffres") == []
    assert hidden_columns_du_jeu(None, "attributions") is None
    assert hidden_columns_du_jeu({}, "attributions") is None
    assert store_avec_hidden_columns(None, "attributions", ["x"]) == {
        "attributions": ["x"]
    }
    # Le store reçu n'est pas modifié en place.
    assert store_avec_hidden_columns(store, "attributions", []) == {
        "attributions": [],
        "appels-doffres": [],
    }
    assert store == {"attributions": ["objet"], "appels-doffres": []}


def test_jeu_depuis_persistence():
    from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS, jeu_depuis_persistence

    assert jeu_depuis_persistence(True) is ATTRIBUTIONS
    assert jeu_depuis_persistence("appels-doffres") is APPELS_DOFFRES


@pytest.mark.usefixtures("sans_abonnement")
def test_layout_donnees_ao(tableau_mod):
    rendu = str(tableau_mod.layout(donnees="appels-doffres"))
    assert '"appels-doffres"' in rendu or "'appels-doffres'" in rendu
    assert "statut" in rendu  # colonnes AO dans la grille


@pytest.mark.usefixtures("sans_abonnement")
def test_layout_par_defaut_attributions(tableau_mod):
    rendu = str(tableau_mod.layout())
    assert "persistence=True" in rendu


def test_bascule_vers_ao(tableau_mod):
    persistence, defs, picker, persiste = tableau_mod.basculer_donnees(
        "appels-doffres", True, {"attributions": ["objet"]}
    )
    assert persistence == "appels-doffres"
    assert "statut" in {d.get("field") for d in defs}
    assert persiste == "appels-doffres"
    assert picker is not no_update


def test_bascule_sans_effet_si_jeu_deja_affiche(tableau_mod):
    assert tableau_mod.basculer_donnees("attributions", True, None) == (no_update,) * 4


def test_menu_au_chargement(tableau_mod):
    assert tableau_mod.restaurer_donnees("", "appels-doffres") == "appels-doffres"
    assert (
        tableau_mod.restaurer_donnees("?donnees=attributions", "appels-doffres")
        == "attributions"
    )


def test_colonnes_masquees_ecrites_par_jeu(tableau_mod):
    from src.datasets import APPELS_DOFFRES, colonnes_grille

    colonnes = colonnes_grille(APPELS_DOFFRES)
    lignes = [{"id": c} for c in colonnes if c != "statut"]
    store = tableau_mod.update_hidden_columns_from_checkboxes(
        lignes, ["objet"], "appels-doffres"
    )
    assert store == {"attributions": ["objet"], "appels-doffres": ["statut"]}


def test_columndefs_du_jeu_de_la_grille(tableau_mod):
    defs = tableau_mod.apply_hidden_columns(
        {"appels-doffres": ["objet"]}, None, "appels-doffres"
    )
    par_champ = {d.get("field"): d for d in defs}
    assert "statut" in par_champ
    assert par_champ["objet"].get("hide") is True


def test_cases_du_jeu_de_la_grille(tableau_mod):
    coches, _ = tableau_mod.update_checkboxes_from_hidden_columns(
        True, {"attributions": [], "appels-doffres": ["statut"]}, "appels-doffres"
    )
    assert "statut" not in coches["ids"]
    assert "objet" in coches["ids"]


def test_jeu_depuis_persistence_inconnue():
    from src.datasets import ATTRIBUTIONS, jeu_depuis_persistence

    assert jeu_depuis_persistence("inconnu") is ATTRIBUTIONS
