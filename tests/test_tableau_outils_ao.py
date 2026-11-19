"""Outils de /tableau en mode appels d'offres (#152, spec §3 « Outils en mode
AO ») : compteur, téléchargement, vues, mode observatoire, introduction,
JSON-LD, pastilles et raccourci « filtrer cet acheteur »."""

import json
from unittest.mock import patch

import pytest
from dash import no_update

from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS

_INFOBULLE_GZ = "Fichier compressé (.gz) : sous Windows, l'ouvrir avec 7-Zip"
_FILTRE_AO = {"objet": {"filterType": "text", "type": "contains", "filter": "24-1"}}


def _fake_user(user_id):
    user = type("U", (), {})()
    user.is_authenticated = True
    user.id = user_id
    return user


def test_meta_ao(tableau_mod):
    nb_rows, disabled, texte, title, href = tableau_mod.update_meta(
        2, 1, None, "appels-doffres"
    )
    assert nb_rows == "1 appel d'offres (2 lignes et lots)"
    assert disabled is False
    assert texte == "Télécharger toutes les données"
    assert title == _INFOBULLE_GZ
    assert href == APPELS_DOFFRES.url_csv_complet


def test_meta_attributions_meme_infobulle(tableau_mod):
    *_, title, href = tableau_mod.update_meta(2, 1, None, "attributions")
    assert title == _INFOBULLE_GZ
    assert href == ATTRIBUTIONS.url_csv_complet


def test_download_ao_nom_fichier(tableau_mod, sans_abonnement, monkeypatch):
    monkeypatch.setattr("src.utils.suivi.set_props", lambda *a, **kw: None)
    out = tableau_mod.download_data(
        1, _FILTRE_AO, None, 2, None, APPELS_DOFFRES.persistence
    )
    assert out["filename"].startswith("appels-doffres_")
    assert out["filename"].endswith(".xlsx")


def test_save_view_ao_table_name(tableau_mod, compte_abonne, monkeypatch):
    from src.saved_views import db as saved_views_db

    monkeypatch.setattr(tableau_mod, "current_user_has_subscription", lambda: True)
    saved_views_db.init_schema()
    with patch.object(tableau_mod, "current_user", _fake_user(compte_abonne)):
        tableau_mod.save_view(1, "Vue AO", _FILTRE_AO, [], APPELS_DOFFRES.persistence)
        menu = tableau_mod.populate_saved_views_menu(
            "/tableau", None, APPELS_DOFFRES.persistence
        )
        menu_attributions = tableau_mod.populate_saved_views_menu(
            "/tableau", None, ATTRIBUTIONS.persistence
        )
        options = tableau_mod.populate_overwrite_select(
            True, APPELS_DOFFRES.persistence
        )
    noms = [
        v["name"]
        for v in saved_views_db.list_views(compte_abonne, "tableau-appels-doffres")
    ]
    assert "Vue AO" in noms
    assert "Vue AO" not in [
        v["name"] for v in saved_views_db.list_views(compte_abonne, "tableau")
    ]
    assert "Vue AO" in str(menu)
    assert "Vue AO" not in str(menu_attributions)
    assert {"label": "Vue AO", "value": "Vue AO"} in options


def test_mode_observatoire_desactive_en_ao(tableau_mod, monkeypatch):
    monkeypatch.setattr(tableau_mod, "current_user_has_subscription", lambda: True)
    desactive, title, valeur = tableau_mod.toggle_mode_observatoire_control(
        "/tableau", "appels-doffres", True
    )
    assert desactive is True
    assert valeur is False
    assert title == "Pas encore disponible pour les appels d'offres"


def test_mode_observatoire_preference_retrouvee_sur_les_attributions(
    tableau_mod, monkeypatch
):
    monkeypatch.setattr(tableau_mod, "current_user_has_subscription", lambda: True)
    assert tableau_mod.toggle_mode_observatoire_control("/tableau", True, True) == (
        False,
        "",
        True,
    )


def test_mode_observatoire_layout_ao(tableau_mod):
    markup = str(tableau_mod._layout(True, APPELS_DOFFRES)).replace(" ", "")
    assert "tableau-mode-observatoire',value=False,disabled=True" in markup
    assert "Pasencoredisponiblepourlesappelsd'offres" in markup


def test_cards_non_calculees_en_ao(tableau_mod, monkeypatch):
    monkeypatch.setattr(tableau_mod, "current_user_has_subscription", lambda: True)
    monkeypatch.setattr(
        tableau_mod,
        "_cards_pour_filtre",
        lambda *a: (_ for _ in ()).throw(AssertionError),
    )
    children, classe = tableau_mod.update_mode_observatoire_cards(
        True, _FILTRE_AO, None, APPELS_DOFFRES.persistence
    )
    assert children is no_update
    assert "d-none" in classe


def test_introduction_et_jsonld_par_jeu(tableau_mod):
    intro, (jsonld,), aide = tableau_mod.update_introduction(APPELS_DOFFRES.persistence)
    nb_ao = len(tableau_mod.colonnes_grille(APPELS_DOFFRES))
    assert f"parmi {nb_ao} colonnes" in aide
    assert "appels d'offres" in intro
    assert "marchés attribués" not in intro
    assert f"jusqu'à {len(tableau_mod.colonnes_grille(APPELS_DOFFRES))}" in intro
    donnees = json.loads(jsonld)
    assert "appels d'offres" in donnees["description"].lower()
    assert donnees["distribution"][0]["contentUrl"] == APPELS_DOFFRES.url_csv_complet
    assert donnees["sameAs"] == (
        "https://www.data.gouv.fr/datasets/6a26929bee84b87c37602925"
    )
    assert donnees["temporalCoverage"] == "2024-01-01/.."

    intro, (jsonld,), aide = tableau_mod.update_introduction(ATTRIBUTIONS.persistence)
    assert f"parmi {len(tableau_mod.colonnes_grille(ATTRIBUTIONS))} colonnes" in aide
    assert "marchés attribués" in intro
    assert "DECP" in json.loads(jsonld)["name"]


@pytest.mark.usefixtures("sans_abonnement")
def test_mode_emploi_layout_ao(tableau_mod):
    rendu = str(tableau_mod.layout(donnees="appels-doffres"))
    assert f"parmi {len(tableau_mod.colonnes_grille(APPELS_DOFFRES))} colonnes" in rendu


def _callback_pastilles(sortie: str, nom: str):
    """Fonction d'un callback des pastilles, enregistrée par
    register_filter_pills_callbacks (fonction interne, donc introuvable par
    import). Dash déplace les callbacks globaux dans `app.callback_map` au
    premier démarrage d'un serveur : on cherche dans les deux."""
    from dash._callback import GLOBAL_CALLBACK_MAP

    from src.app import app

    return next(
        cb["callback"].__wrapped__
        for cle, cb in [*GLOBAL_CALLBACK_MAP.items(), *app.callback_map.items()]
        if cle.startswith(sortie) and cb["callback"].__wrapped__.__name__ == nom
    )


def test_pastilles_suivent_le_jeu_de_la_grille(tableau_mod, monkeypatch):
    monkeypatch.setattr(
        "src.pages._compte_shell.current_user_has_subscription", lambda: False
    )
    render = _callback_pastilles("tableau-filter-pills.children", "_render")
    filtre = {"statut": {"filterType": "text", "type": "contains", "filter": "x"}}
    libelle = APPELS_DOFFRES.data_schema["statut"]["title"]

    assert libelle in str(render(filtre, None, APPELS_DOFFRES.persistence))
    # Colonne inconnue des attributions : aucune pastille libellée.
    assert libelle not in str(render(filtre, None, ATTRIBUTIONS.persistence))


def test_clic_pastille_devoile_la_colonne_du_jeu_affiche(tableau_mod, monkeypatch):
    from src.utils import filter_pills

    devoiler = _callback_pastilles("tableau-hidden-columns.data", "_devoiler")

    class _Ctx:
        triggered_id = {"type": "tableau-filter-pill", "col": "statut"}
        triggered = [{"value": 1}]

    monkeypatch.setattr(filter_pills, "ctx", _Ctx)
    store = {"attributions": ["objet"], "appels-doffres": ["statut", "type"]}

    assert devoiler([1], store, APPELS_DOFFRES.persistence) == {
        "attributions": ["objet"],
        "appels-doffres": ["type"],
    }


def test_lien_filtrer_acheteur_ao():
    from src.utils.grid import fetch_grid_page

    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, None, 0, 10, operateurs=False)
    assert any("donnees=appels-doffres" in r["acheteur_nom"] for r in rows)
    rows, _, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 10, operateurs=False)
    assert not any("donnees=" in r.get("acheteur_nom", "") for r in rows)


def test_uid_ao_sans_lien_de_fiche():
    """Pas de page détail pour un AO : uid et id restent du texte brut."""
    from src.utils.grid import fetch_grid_page

    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, None, 0, 10, operateurs=False)
    assert rows
    for r in rows:
        assert "/attributions/" not in r.get("uid", "")
        assert "/attributions/" not in r.get("id", "")
        assert "<a" not in r.get("uid", "")


def test_uid_attributions_garde_le_lien_de_fiche():
    from src.utils.grid import fetch_grid_page

    rows, _, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 10, operateurs=False)
    assert rows
    assert all('<a href = "/attributions/' in r["uid"] for r in rows)
