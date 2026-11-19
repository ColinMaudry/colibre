"""/tableau : bascule attributions ⇄ appels d'offres dans le navigateur (#152).

Une seule grille, un état par jeu : changer `persistence` de la grille fait
restaurer par Dash les filtres enregistrés pour le jeu choisi.
"""

from dash.testing.composite import DashComposite
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

CHAMP_OBJET = '#tableau_grid .ag-floating-filter[col-id="objet"] input'


def _filtrer_objet(dash_duo: DashComposite, valeur: str) -> None:
    champ = dash_duo.find_element(CHAMP_OBJET)
    champ.clear()
    champ.send_keys(valeur)
    champ.send_keys(Keys.ENTER)


def _choisir_donnees(dash_duo: DashComposite, libelle: str) -> None:
    dash_duo.find_element("#tableau-donnees").click()
    option = WebDriverWait(dash_duo.driver, 10).until(
        lambda d: next(
            (
                o
                for o in d.find_elements(By.CSS_SELECTOR, ".dash-dropdown-option")
                if o.text.strip() == libelle
            ),
            None,
        )
    )
    option.click()


def _valeur_du_menu(dash_duo: DashComposite) -> str:
    return dash_duo.find_element("#tableau-donnees .dash-dropdown-value").text


def test_bascule_conserve_filtre_par_jeu(dash_duo: DashComposite):
    from src.app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_page(f"{dash_duo.server_url}/tableau")
    dash_duo.wait_for_element(".ag-center-cols-container .ag-row", timeout=10)

    # 1. Filtre des attributions.
    _filtrer_objet(dash_duo, "Objet test")
    dash_duo.wait_for_contains_text("#nb_rows", "1 marché (1 ligne)", timeout=10)

    # 2. Appels d'offres : aucun filtre enregistré pour ce jeu.
    _choisir_donnees(dash_duo, "Appels d'offres")
    dash_duo.wait_for_contains_text(
        "#nb_rows", "3 appels d'offres (4 lignes et lots)", timeout=10
    )

    # 3. Filtre propre aux appels d'offres.
    _filtrer_objet(dash_duo, "24-1")
    dash_duo.wait_for_contains_text(
        "#nb_rows", "1 appel d'offres (2 lignes et lots)", timeout=10
    )

    # 4. L'URL suit le jeu affiché.
    assert "donnees=appels-doffres" in dash_duo.driver.current_url

    # 5. Retour aux attributions : leur filtre est restauré.
    _choisir_donnees(dash_duo, "Attributions")
    WebDriverWait(dash_duo.driver, 10).until(
        lambda _d: dash_duo.find_element(CHAMP_OBJET).get_attribute("value")
        == "Objet test"
    )
    assert "donnees=attributions" in dash_duo.driver.current_url

    # 6. Sans paramètre, le menu reprend le dernier jeu choisi.
    dash_duo.wait_for_page(f"{dash_duo.server_url}/tableau")
    dash_duo.wait_for_element(".ag-center-cols-container .ag-row", timeout=10)
    WebDriverWait(dash_duo.driver, 10).until(
        lambda _d: _valeur_du_menu(dash_duo) == "Attributions"
    )
    assert dash_duo.find_element(CHAMP_OBJET).get_attribute("value") == "Objet test"


def test_derniere_valeur_appels_doffres_restauree(dash_duo: DashComposite):
    """Valeur locale « appels-doffres » : la grille bascule après le rendu."""
    from src.app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_page(f"{dash_duo.server_url}/tableau")
    dash_duo.wait_for_element(".ag-center-cols-container .ag-row", timeout=10)
    _choisir_donnees(dash_duo, "Appels d'offres")
    dash_duo.wait_for_contains_text(
        "#nb_rows", "3 appels d'offres (4 lignes et lots)", timeout=10
    )

    dash_duo.wait_for_page(f"{dash_duo.server_url}/tableau")
    WebDriverWait(dash_duo.driver, 10).until(
        lambda _d: _valeur_du_menu(dash_duo) == "Appels d'offres"
    )
    dash_duo.wait_for_contains_text(
        "#nb_rows", "3 appels d'offres (4 lignes et lots)", timeout=10
    )
    dash_duo.wait_for_element(
        '#tableau_grid .ag-header-cell[col-id="statut"]', timeout=10
    )
