import polars as pl
import pytest


@pytest.fixture
def sample_lff():
    """Small LazyFrame with the columns needed by add_links / format_values."""
    return pl.LazyFrame(
        [
            {
                "uid": "u1",
                "id": "u1",
                "acheteur_id": "12345678900011",
                "acheteur_nom": "Mairie de Test",
                "titulaire_id": "98765432100022",
                "titulaire_nom": "Entreprise Test",
                "titulaire_typeIdentifiant": "SIRET",
                "objet": "Travaux divers",
                "montant": 12500.0,
                "dateNotification": "2025-03-15",
                "codeCPV": "45000000",
                "dureeRestanteMois": 6,
                "titulaire_distance": 42.0,
            }
        ]
    )


def _colonnes(jeu):
    from src.datasets import colonnes_grille

    return colonnes_grille(jeu)


def test_postprocess_page_adds_marche_column():
    """postprocess_page doit créer une colonne 'marche' en première position,
    un lien 🔍 vers /attributions/{uid}, tout en conservant la colonne uid."""
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import postprocess_page

    dff = pl.DataFrame({"uid": ["abc"], "objet": ["Travaux divers"]})
    result = postprocess_page(ATTRIBUTIONS, dff)

    # 'marche' existe et est la première colonne
    assert result.columns[0] == "marche"
    # Lien loupe vers la fiche du marché
    assert "/attributions/abc" in result["marche"][0]
    assert "🔍" in result["marche"][0]
    # uid est conservée et reste un lien affichant sa propre valeur
    assert "uid" in result.columns
    assert "abc" in result["uid"][0]


def test_postprocess_page_without_uid_has_no_marche():
    """Sans colonne uid, aucune colonne 'marche' n'est ajoutée."""
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import postprocess_page

    dff = pl.DataFrame({"objet": ["Travaux divers"]})
    result = postprocess_page(ATTRIBUTIONS, dff)

    assert "marche" not in result.columns


def test_postprocess_page_loupe_ao_vers_l_avis():
    from src.datasets import APPELS_DOFFRES
    from src.utils.table import postprocess_page

    dff = pl.DataFrame({"uid": ["boamp_1_0"], "urlAvis": ["https://www.boamp.fr/x"]})
    loupe = postprocess_page(APPELS_DOFFRES, dff)["marche"][0]

    assert loupe == (
        '<a href="https://www.boamp.fr/x" target="_blank" rel="noopener" '
        'title="Voir l\'avis">🔍</a>'
    )


def test_format_values_formate_montant_estime_en_euros():
    from src.utils.table import format_values

    dff = pl.DataFrame({"montantEstime": ["12500.0"]})

    assert format_values(dff)["montantEstime"][0] == "12 500 €"


def test_colonnes_masquees_par_defaut_des_ao():
    from src.datasets import APPELS_DOFFRES
    from src.utils.table import get_default_hidden_columns

    tableau = get_default_hidden_columns(APPELS_DOFFRES, "tableau")
    acheteur = get_default_hidden_columns(APPELS_DOFFRES, "acheteur")

    assert set(_colonnes(APPELS_DOFFRES)) - set(tableau) == set(
        APPELS_DOFFRES.colonnes_visibles
    ) & set(_colonnes(APPELS_DOFFRES))
    assert "acheteur_nom" not in tableau
    assert "acheteur_nom" in acheteur
    assert "urlAvis" not in tableau


def test_selecteur_ao_sans_colonne_hors_grille():
    from src.datasets import APPELS_DOFFRES
    from src.utils.table import selection_from_hidden_columns

    assert "urlAvis" not in selection_from_hidden_columns(APPELS_DOFFRES, [])["ids"]


# Sélecteur de colonnes en AG Grid (#141) : conversion entre les lignes cochées
# (`selectedRows`) et la liste des colonnes masquées du store.


def test_hidden_columns_from_selection_masque_les_colonnes_non_cochees():
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import hidden_columns_from_selection

    colonnes = _colonnes(ATTRIBUTIONS)
    cochees = [colonnes[2], colonnes[0]]  # ordre volontairement inversé
    # Lignes telles qu'AG Grid les réémet : la ligne entière, pas que l'id.
    lignes = [{"id": c, "name": f"titre {c}", "description": "…"} for c in cochees]

    masquees = hidden_columns_from_selection(ATTRIBUTIONS, lignes)

    assert masquees == [c for c in colonnes if c not in cochees]
    assert colonnes[1] in masquees
    assert colonnes[0] not in masquees and colonnes[2] not in masquees


@pytest.mark.parametrize("selection", [[], None])
def test_hidden_columns_from_selection_vide_masque_tout(selection):
    """Tout décocher est un choix explicite : toutes les colonnes masquées."""
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import hidden_columns_from_selection

    colonnes = _colonnes(ATTRIBUTIONS)
    assert len(colonnes) > 3
    assert hidden_columns_from_selection(ATTRIBUTIONS, selection) == colonnes


def test_selection_from_hidden_columns_coche_les_colonnes_visibles():
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import selection_from_hidden_columns

    colonnes = _colonnes(ATTRIBUTIONS)
    masquees = [colonnes[3], colonnes[1]]

    selection = selection_from_hidden_columns(ATTRIBUTIONS, masquees)

    assert selection == {"ids": [c for c in colonnes if c not in masquees]}
    assert colonnes[0] in selection["ids"]


def test_selection_from_hidden_columns_vide_coche_tout():
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import selection_from_hidden_columns

    assert selection_from_hidden_columns(ATTRIBUTIONS, []) == {
        "ids": _colonnes(ATTRIBUTIONS)
    }


def test_selection_et_colonnes_masquees_aller_retour():
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import (
        hidden_columns_from_selection,
        selection_from_hidden_columns,
    )

    colonnes = _colonnes(ATTRIBUTIONS)
    masquees = [colonnes[1], colonnes[4], colonnes[-1]]
    lignes = [
        {"id": i} for i in selection_from_hidden_columns(ATTRIBUTIONS, masquees)["ids"]
    ]

    assert hidden_columns_from_selection(ATTRIBUTIONS, lignes) == masquees


def test_hidden_columns_from_selection_accepte_la_forme_ids():
    """La valeur posée par le serveur (`{"ids": [...]}`) redéclenche aussi le
    callback « cases → store » : Dash chaîne les callbacks sur la sortie écrite,
    avant qu'AG Grid ne réémette la sélection sous forme de lignes. Vu en
    navigateur : sans ce cas, le callback levait une erreur (HTTP 500)."""
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import hidden_columns_from_selection

    colonnes = _colonnes(ATTRIBUTIONS)
    cochees = [colonnes[0], colonnes[2]]

    masquees = hidden_columns_from_selection(ATTRIBUTIONS, {"ids": cochees})

    assert masquees == [c for c in colonnes if c not in cochees]
    assert colonnes[1] in masquees


def test_add_links_ajoute_le_raccourci_tableau(sample_lff):
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import add_links

    dff = add_links(ATTRIBUTIONS, sample_lff.collect())
    cell_acheteur = dff["acheteur_nom"][0]
    cell_titulaire = dff["titulaire_nom"][0]
    # Lien vers la page Tableau avec le bon paramètre d'URL
    assert 'href="/tableau?acheteur_id=12345678900011"' in cell_acheteur
    assert 'href="/tableau?titulaire_id=98765432100022"' in cell_titulaire
    # L'icône porte le lien, avec une infobulle explicite
    assert "/assets/icone-tableau.svg" in cell_acheteur
    assert 'title="Voir dans le tableau"' in cell_acheteur
    # Le raccourci Observatoire est conservé à côté
    assert 'href="/observatoire?acheteur_id=12345678900011"' in cell_acheteur
    assert 'href="/observatoire?titulaire_id=98765432100022"' in cell_titulaire


def test_add_links_sans_raccourci_si_identifiant_non_siret():
    from src.datasets import ATTRIBUTIONS
    from src.utils.table import add_links

    dff = pl.DataFrame(
        {
            "titulaire_id": ["98765432100022"],
            "titulaire_nom": ["Entreprise Test"],
            "titulaire_typeIdentifiant": ["SIREN"],
        }
    )
    out = add_links(ATTRIBUTIONS, dff)
    assert "/tableau?" not in out["titulaire_nom"][0]


def test_default_hidden_columns_tableau_sans_warning(caplog):
    import logging

    from src.datasets import ATTRIBUTIONS
    from src.utils.table import colonnes_grille, get_default_hidden_columns

    with caplog.at_level(logging.WARNING):
        masquees = get_default_hidden_columns(ATTRIBUTIONS, "tableau")
    assert "Invalid page" not in caplog.text
    assert masquees == [
        c
        for c in colonnes_grille(ATTRIBUTIONS)
        if c not in ATTRIBUTIONS.colonnes_visibles
    ]
