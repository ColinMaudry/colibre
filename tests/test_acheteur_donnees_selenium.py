"""Fiche acheteur : menu « Attributions / Appels d'offres » dans le navigateur
(#152). Le jeu choisi est gardé en local, commun à toutes les fiches."""

import time

from dash.testing.composite import DashComposite
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

LIGNES = "#acheteur-grid-container .ag-center-cols-container .ag-row"


def _choisir_donnees(dash_duo: DashComposite, libelle: str) -> None:
    menu = dash_duo.find_element("#acheteur-donnees")
    # Le menu est sous les cartes de la fiche : le centrer avant de cliquer.
    dash_duo.driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'})", menu
    )
    time.sleep(0.5)  # défilement fini (même précaution que les sélecteurs)
    menu.click()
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


def _attendre_menu(dash_duo: DashComposite, libelle: str) -> None:
    WebDriverWait(dash_duo.driver, 10).until(
        lambda _d: dash_duo.find_element("#acheteur-donnees .dash-dropdown-value").text
        == libelle
    )


def test_choix_ao_persiste_apres_rechargement(dash_duo: DashComposite):
    from src.app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_page(f"{dash_duo.server_url}/acheteurs/123")
    dash_duo.wait_for_element(LIGNES, timeout=15)
    _attendre_menu(dash_duo, "Attributions")
    dash_duo.wait_for_text_to_equal(
        "#acheteur_grid_titre", "Derniers marchés publics attribués", timeout=10
    )

    # 1-2. Appels d'offres : compteur du jeu.
    _choisir_donnees(dash_duo, "Appels d'offres")
    dash_duo.wait_for_contains_text(
        "#acheteur_nb_rows", "1 appel d'offres (2 lignes et lots)", timeout=10
    )

    # 3. Rechargement : le choix est conservé.
    dash_duo.wait_for_page(f"{dash_duo.server_url}/acheteurs/123")
    dash_duo.wait_for_element(LIGNES, timeout=15)
    _attendre_menu(dash_duo, "Appels d'offres")
    dash_duo.wait_for_text_to_equal(
        "#acheteur_grid_titre", "Derniers appels d'offres publiés", timeout=10
    )
    dash_duo.wait_for_contains_text(
        "#acheteur_nb_rows", "1 appel d'offres (2 lignes et lots)", timeout=10
    )


def test_acheteur_sans_attribution_ouvre_les_ao_sans_changer_le_choix(
    dash_duo: DashComposite,
):
    from src.app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_page(f"{dash_duo.server_url}/acheteurs/999")
    dash_duo.wait_for_element(LIGNES, timeout=15)
    _attendre_menu(dash_duo, "Appels d'offres")
    dash_duo.wait_for_contains_text(
        "#acheteur_nb_rows", "1 appel d'offres (1 ligne et lot)", timeout=10
    )

    # La préférence locale (attributions par défaut) n'a pas été écrasée.
    dash_duo.wait_for_page(f"{dash_duo.server_url}/acheteurs/123")
    dash_duo.wait_for_element(LIGNES, timeout=15)
    _attendre_menu(dash_duo, "Attributions")
