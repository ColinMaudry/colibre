from datetime import date

import polars as pl

from src.alertes.rendu import rendre_alerte
from src.alertes.selection import Selection
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS
from src.utils import DOMAIN_NAME

BASE = f"https://{DOMAIN_NAME}"


def _attribution(uid="A", **champs):
    ligne = {
        "uid": uid,
        "objet": f"Objet {uid}",
        "acheteur_id": "123",
        "acheteur_nom": "Ville de Paris",
        "acheteur_departement_code": "75",
        "lieuExecution_code": None,
        "montant_rationalise": 1234.56,
        "dateNotification": date(2026, 6, 15),
        "titulaires": [{"id": "T1", "nom": "Titulaire 1", "dep": "35"}],
    }
    return ligne | champs


def _ao(uid="S_1_1", **champs):
    ligne = {
        "uid": uid,
        "urlAvis": "https://boamp.fr/avis/1",
        "objet": "Nettoyage",
        "lotId": "2",
        "lotIntitule": "Vitres",
        "acheteur_id": "123",
        "acheteur_nom": "Ville de Paris",
        "acheteur_departement_code": "75",
        "lieuExecution_code": None,
        "codeCPV": "90910000",
        "dateLimiteReponse": date(2026, 12, 20),
        "montantEstime": 1000.0,
        "datePublicationInitiale": date(2026, 12, 1),
    }
    return ligne | champs


def sel(nombre=0, lignes=None):
    return Selection(nombre=nombre, lignes=pl.DataFrame(lignes or []))


def _attr(n):
    return sel(n, [_attribution(f"U{i}") for i in range(min(n, 30))])


def _aos(n):
    return sel(n, [_ao(f"S_{i}_1") for i in range(min(n, 30))])


def test_objet_trois_cas():
    def objet(jeu, nouveaux, modifies):
        return rendre_alerte("X", "tok", jeu, nouveaux, modifies)[0]

    assert (
        objet(ATTRIBUTIONS, _attr(3), sel()) == "3 nouvelles attributions pour la vue X"
    )
    assert (
        objet(ATTRIBUTIONS, sel(), _attr(1)) == "1 attribution modifiée pour la vue X"
    )
    assert (
        objet(ATTRIBUTIONS, _attr(3), _attr(2))
        == "3 nouvelles attributions et 2 modifiées pour la vue X"
    )
    assert (
        objet(APPELS_DOFFRES, _aos(1), sel()) == "1 nouvel appel d'offres pour la vue X"
    )
    assert (
        objet(APPELS_DOFFRES, sel(), _aos(1))
        == "1 appel d'offres modifié pour la vue X"
    )
    assert (
        objet(APPELS_DOFFRES, _aos(2), _aos(2))
        == "2 nouveaux appels d'offres et 2 modifiés pour la vue X"
    )


def test_tableau_vide_omis():
    _, html, texte = rendre_alerte("X", "tok", ATTRIBUTIONS, _attr(2), sel())
    assert "Nouvelles attributions" in html and "Nouvelles attributions" in texte
    assert "Attributions modifiées" not in html
    assert "Attributions modifiées" not in texte


def test_cellule_acheteur_lieu_ou_departement():
    lignes = [
        _attribution("A", lieuExecution_code="75056"),
        _attribution("B", acheteur_departement_code="35"),
    ]
    _, html, texte = rendre_alerte("X", "tok", ATTRIBUTIONS, sel(2, lignes), sel())
    assert "(lieu d&#39;exécution : 75056)" in html
    assert "(lieu d'exécution : 75056)" in texte
    assert "(35)" in html and "(35)" in texte
    assert f"{BASE}/acheteurs/123" in html
    assert f"{BASE}/acheteurs/123) (35)" in texte


def test_titulaires_trois_puis_autres():
    titulaires = [
        {"id": f"T{i}", "nom": f"Titulaire {i}", "dep": "35"} for i in range(5)
    ]
    lignes = [_attribution(titulaires=titulaires)]
    _, html, texte = rendre_alerte("X", "tok", ATTRIBUTIONS, sel(1, lignes), sel())
    for corps in (html, texte):
        assert "Titulaire 2" in corps and "Titulaire 3" not in corps
        assert "+2 autres" in corps
    assert f"{BASE}/titulaires/T0" in html
    assert f"{BASE}/titulaires/T0) (35), [Titulaire 1]" in texte


def test_champs_nuls():
    attributions = [
        _attribution(
            acheteur_id=None,
            acheteur_departement_code=None,
            montant_rationalise=None,
            dateNotification=None,
            titulaires=[{"id": None, "nom": "Sans id", "dep": None}],
        )
    ]
    aos = [
        _ao(
            acheteur_id=None,
            lotId=None,
            lotIntitule=None,
            dateLimiteReponse=None,
            montantEstime=None,
            urlAvis=None,
        )
    ]
    for jeu, lignes in ((ATTRIBUTIONS, attributions), (APPELS_DOFFRES, aos)):
        _, html, texte = rendre_alerte("X", "tok", jeu, sel(1, lignes), sel())
        assert "None" not in html and "None" not in texte
        assert "/acheteurs/" not in html and "/titulaires/" not in html


def test_objet_et_lot_selon_les_champs():
    lignes = [
        _ao("S_1_1"),
        _ao("S_2_1", objet="Travaux", lotIntitule=None),
        _ao("S_3_1", objet="Études", lotId=None, lotIntitule=None),
    ]
    _, html, _ = rendre_alerte("X", "tok", APPELS_DOFFRES, sel(3, lignes), sel())
    assert "Nettoyage — lot 2 : Vitres" in html
    assert "Travaux — lot 2<" in html
    assert "Études<" in html
    assert 'href="https://boamp.fr/avis/1"' in html
    assert "90910000" in html and "20/12" in html and "1 000 €" in html


def test_voir_toutes_seulement_a_30():
    _, html, texte = rendre_alerte("X", "tok", ATTRIBUTIONS, _attr(35), sel())
    assert "Voir toutes les données de la vue" in html
    assert "Voir toutes les données de la vue" in texte
    _, html, texte = rendre_alerte("X", "tok", ATTRIBUTIONS, _attr(29), sel())
    assert "Voir toutes les données de la vue" not in html
    assert "Voir toutes les données de la vue" not in texte


def test_echappement():
    lignes = [_attribution(objet="<script>a</script> | [x](y)")]
    _, html, texte = rendre_alerte("A&B", "tok", ATTRIBUTIONS, sel(1, lignes), sel())
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "A&amp;B" in html
    assert "\\|" in texte
    assert "[x](y)" not in texte


def test_liens_absolus_et_formats():
    _, html, texte = rendre_alerte("Ma vue", "tok", ATTRIBUTIONS, _attr(1), sel())
    for corps in (html, texte):
        assert f"{BASE}/attributions/U0" in corps
        assert f"{BASE}/tableau?vue=tok_ma-vue" in corps
        assert "1 234,56 €" in corps
        assert "15/06" in corps
        assert f"{BASE}/compte/vues" in corps
        assert "Gérer mes alertes" in corps
    assert "La vue" in texte and "a détecté 1 nouvelle attribution" in texte
