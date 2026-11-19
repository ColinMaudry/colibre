"""Fiche acheteur : menu « Attributions / Appels d'offres » et téléchargement
complet en deux feuilles (#152)."""

import io
import zipfile

import openpyxl
import pytest
from dash import no_update

import src.app  # noqa: F401  # instancie l'app → pages et callbacks enregistrés
from src.datasets import APPELS_DOFFRES
from src.pages import acheteur
from src.utils.entity_grid import build_entity_grid, entity_scope, fetch_entity_page

pytestmark = pytest.mark.usefixtures("sans_abonnement")


def test_entity_scope_annee_par_jeu():
    where, _params = entity_scope(APPELS_DOFFRES, "acheteur", "123", "2026")
    assert 'YEAR("datePublicationInitiale") = ?' in where


def test_fetch_entity_page_ao():
    _resp, total, unique = fetch_entity_page(
        APPELS_DOFFRES,
        "acheteur",
        "123",
        None,
        {"startRow": 0, "endRow": 100},
        operateurs=False,
    )
    assert (total, unique) == (2, 1)


def test_grille_avec_menu_porte_le_jeu_dans_son_id():
    grille = build_entity_grid(
        APPELS_DOFFRES, "acheteur", "123", None, [], None, menu=True
    )
    assert grille.id == {
        "type": "acheteur-grid",
        "entity_id": "123",
        "year": "Toutes les années",
        "donnees": "appels-doffres",
    }


def test_export_fiche_deux_feuilles():
    ext, ecrire = acheteur.export_fiche_acheteur("123", None)
    buf = io.BytesIO()
    ecrire(buf)
    classeur = openpyxl.load_workbook(buf)
    assert ext == "xlsx"
    assert set(classeur.sheetnames) == {"Attributions", "Appels d'offres"}
    # En-tête + 2 lignes de l'acheteur 123 dans les appels d'offres.
    assert classeur["Appels d'offres"].max_row == 3


def test_export_fiche_annee_sur_la_date_du_jeu():
    _ext, ecrire = acheteur.export_fiche_acheteur("123", "2025")
    buf = io.BytesIO()
    ecrire(buf)
    # Les AO de l'acheteur 123 sont publiés en 2026 : feuille vide (en-tête).
    assert openpyxl.load_workbook(buf)["Appels d'offres"].max_row == 1


def test_export_fiche_zip_au_dela_du_seuil(monkeypatch):
    monkeypatch.setattr(acheteur, "EXCEL_MAX_ROWS", 1)
    ext, ecrire = acheteur.export_fiche_acheteur("123", None)
    buf = io.BytesIO()
    ecrire(buf)
    archive = zipfile.ZipFile(buf)
    assert ext == "zip"
    assert set(archive.namelist()) == {"attributions.csv", "appels-doffres.csv"}
    assert archive.read("appels-doffres.csv").startswith(b"\xef\xbb\xbf")


def test_download_acheteur_data_nom_de_fichier():
    resultat = acheteur.download_acheteur_data(1, "/acheteurs/123", None, "ACHETEUR 1")
    assert resultat["filename"].startswith("colibre_ACHETEUR 1_")
    assert resultat["filename"].endswith(".xlsx")


def test_bouton_actif_si_seuls_des_appels_doffres():
    disabled, _texte, _titre = acheteur.update_download_button_acheteur(
        "/acheteurs/999", None
    )
    assert disabled is False


def test_choix_du_jeu_valeur_locale():
    assert acheteur.choisir_donnees_acheteur("/acheteurs/123", "appels-doffres") == (
        "appels-doffres",
        False,
    )
    assert acheteur.choisir_donnees_acheteur("/acheteurs/123", None) == (
        "attributions",
        False,
    )


def test_choix_du_jeu_acheteur_sans_attribution():
    """Ouverture en AO, marquée « forcée » : la préférence locale n'est pas
    réécrite."""
    assert acheteur.choisir_donnees_acheteur("/acheteurs/999", "attributions") == (
        "appels-doffres",
        True,
    )
    assert acheteur.persister_donnees_acheteur("appels-doffres", True) == (
        no_update,
        False,
    )
    assert acheteur.persister_donnees_acheteur("attributions", False) == (
        "attributions",
        no_update,
    )


def test_titre_et_selecteur_suivent_le_jeu():
    titre, _selecteur = acheteur.afficher_jeu_acheteur("appels-doffres")
    assert titre == "Derniers appels d'offres publiés"
    titre, _selecteur = acheteur.afficher_jeu_acheteur("attributions")
    assert titre == "Derniers marchés publics attribués"


def test_colonnes_masquees_par_jeu():
    store = {"attributions": ["objet"]}
    rows = [{"id": "objet"}]
    nouveau = acheteur.update_hidden_columns_from_checkboxes(
        rows, store, "appels-doffres"
    )
    assert nouveau["attributions"] == ["objet"]
    assert "objet" not in nouveau["appels-doffres"]
    coches, _ = acheteur.update_checkboxes_from_hidden_columns(
        True, ["objet"], "attributions"
    )
    assert "objet" not in coches["ids"]


def test_fiche_acheteur_ao_seul_sans_erreur(monkeypatch):
    monkeypatch.setattr(acheteur, "get_annuaire_data", lambda _siret: None)
    chemin = "/acheteurs/999"
    acheteur.update_acheteur_infos(chemin)
    acheteur.update_acheteur_stats(chemin, None)
    acheteur.update_acheteur_map(chemin, None)
    acheteur.get_top_titulaires(chemin, None)
    acheteur.update_acheteur_distance_histogram(chemin, None)
    assert acheteur.choisir_donnees_acheteur(chemin, None)[0] == APPELS_DOFFRES.cle


def _closure(nom: str, org_type: str):
    """Callback non décoré `nom` de register_entity_grid_callbacks(org_type)."""
    import dash

    from src.app import app

    registres = list(dash._callback.GLOBAL_CALLBACK_MAP.values()) + list(
        app.callback_map.values()
    )
    for entree in registres:
        wrapped = getattr(entree.get("callback"), "__wrapped__", None)
        if wrapped is None or wrapped.__name__ != nom:
            continue
        specs = (entree.get("inputs") or []) + [{"id": entree.get("output")}]
        if any(org_type in str(spec.get("id")) for spec in specs):
            return wrapped
    raise AssertionError(f"{nom} introuvable pour {org_type}")


def test_fiche_titulaire_conserve_letat_des_ao_du_store_partage():
    """`entity-grid-columns-state` est commun aux deux fiches : la fiche
    titulaire lit et écrit l'état des attributions sans perdre celui des AO
    écrit par la fiche acheteur, et lit encore l'ancien format liste."""
    persister = _closure("_persist_column_state", "titulaire")
    etat_ao = [{"colId": "objet", "width": 321}]
    nouveau = [{"colId": "montant", "width": 222}]

    store = persister(nouveau, {"attributions": [], "appels-doffres": etat_ao})
    assert store == {"attributions": nouveau, "appels-doffres": etat_ao}
    assert persister(nouveau, [{"colId": "objet"}]) == {"attributions": nouveau}

    construire = _closure("_build_grid", "titulaire")
    for store in ({"attributions": nouveau, "appels-doffres": etat_ao}, nouveau):
        grille = construire("/titulaires/345", None, None, store)
        largeurs = {d["field"]: d.get("width") for d in grille.columnDefs}
        assert largeurs["montant"] == 222


def test_bouton_zip_au_dela_du_seuil(monkeypatch):
    monkeypatch.setattr(acheteur, "EXCEL_MAX_ROWS", 0)
    disabled, texte, titre = acheteur.update_download_button_acheteur(
        "/acheteurs/123", None
    )
    assert disabled is False
    assert texte == "Télécharger au format ZIP (CSV)"
    assert "archive ZIP contenant un fichier CSV par jeu de données" in titre
