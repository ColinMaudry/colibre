"""Email d'alerte : objet, HTML et version texte (markdown).

Le contexte est entièrement préparé ici (textes formatés, URLs absolues) ;
les gabarits ne font que l'assembler. Une cellule est une liste de fragments
`{"texte", "url"}`, rendus en lien quand `url` est renseignée.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import polars as pl
from jinja2 import Environment, FileSystemLoader

from src.alertes.selection import LIMITE_LIGNES, Selection
from src.datasets import ATTRIBUTIONS, JeuDeDonnees
from src.saved_views.ui import build_view_url
from src.utils import DOMAIN_NAME
from src.utils.pluriel import accorder
from src.utils.table import format_values

_TEMPLATES = Path(__file__).parent / "templates"
_TITULAIRES_AFFICHES = 3


def _echapper_md(valeur) -> str:
    """Texte sûr dans une cellule de tableau markdown. Les retours à la ligne
    deviennent des espaces ; les espaces de bord sont gardés, car une cellule
    assemble plusieurs fragments (« [nom](url) (35) »)."""
    texte = re.sub(r"\s+", " ", str(valeur))
    for caractere in ("\\", "|", "[", "]", "*", "_", "`"):
        texte = texte.replace(caractere, "\\" + caractere)
    return texte


_ENV_HTML = Environment(loader=FileSystemLoader(_TEMPLATES), autoescape=True)
_ENV_MD = Environment(loader=FileSystemLoader(_TEMPLATES), autoescape=False)
_ENV_MD.filters["md"] = _echapper_md


@dataclass(frozen=True)
class _Libelles:
    nouveaux: tuple[str, str]  # « 1 nouvelle attribution », « 2 nouvelles … »
    modifies: tuple[str, str]  # « 1 attribution modifiée »
    modifies_court: tuple[str, str]  # « … et 2 modifiées »
    titre_nouveaux: str
    titre_modifies: str
    entetes: list[str]


_LIBELLES_ATTRIBUTIONS = _Libelles(
    nouveaux=("nouvelle attribution", "nouvelles attributions"),
    modifies=("attribution modifiée", "attributions modifiées"),
    modifies_court=("modifiée", "modifiées"),
    titre_nouveaux="Nouvelles attributions",
    titre_modifies="Attributions modifiées",
    entetes=[
        "Lien",
        "Objet",
        "Acheteur (lieu)",
        "Titulaires (dép.)",
        "Montant",
        "Notification",
    ],
)
_LIBELLES_AO = _Libelles(
    nouveaux=("nouvel appel d'offres", "nouveaux appels d'offres"),
    modifies=("appel d'offres modifié", "appels d'offres modifiés"),
    modifies_court=("modifié", "modifiés"),
    titre_nouveaux="Nouveaux appels d'offres",
    titre_modifies="Appels d'offres modifiés",
    entetes=[
        "Avis",
        "Objet + lot",
        "Acheteur (lieu)",
        "Code CPV",
        "Date limite",
        "Montant estimé",
    ],
)


def _fragment(texte, url: str | None = None) -> dict:
    return {"texte": "" if texte is None else str(texte), "url": url}


def _url(chemin: str, ident) -> str | None:
    return f"https://{DOMAIN_NAME}/{chemin}/{ident}" if ident else None


def _jour_mois(valeur) -> str:
    return valeur.strftime("%d/%m") if valeur else ""


def _acheteur(ligne: dict) -> list[dict]:
    fragments = [
        _fragment(ligne["acheteur_nom"], _url("acheteurs", ligne["acheteur_id"]))
    ]
    if ligne["lieuExecution_code"]:
        fragments.append(
            _fragment(f" (lieu d'exécution : {ligne['lieuExecution_code']})")
        )
    elif ligne["acheteur_departement_code"]:
        fragments.append(_fragment(f" ({ligne['acheteur_departement_code']})"))
    return fragments


def _titulaires(titulaires: list[dict]) -> list[dict]:
    fragments = []
    for i, titulaire in enumerate(titulaires[:_TITULAIRES_AFFICHES]):
        if i:
            fragments.append(_fragment(", "))
        fragments.append(
            _fragment(titulaire["nom"], _url("titulaires", titulaire["id"]))
        )
        if titulaire["dep"]:
            fragments.append(_fragment(f" ({titulaire['dep']})"))
    reste = len(titulaires) - _TITULAIRES_AFFICHES
    if reste > 0:
        fragments.append(_fragment(f" +{reste} {accorder(reste, 'autre')}"))
    return fragments


def _objet_et_lot(ligne: dict) -> str:
    lot_id, intitule = ligne["lotId"], ligne["lotIntitule"]
    if lot_id and intitule:
        suffixe = f" — lot {lot_id} : {intitule}"
    elif lot_id:
        suffixe = f" — lot {lot_id}"
    elif intitule:
        suffixe = f" — {intitule}"
    else:
        suffixe = ""
    return f"{ligne['objet'] or ''}{suffixe}"


def _cellules_attribution(ligne: dict) -> list[list[dict]]:
    return [
        [_fragment("Voir", _url("attributions", ligne["uid"]))],
        [_fragment(ligne["objet"])],
        _acheteur(ligne),
        _titulaires(ligne["titulaires"] or []),
        [_fragment(ligne["montant_rationalise"])],
        [_fragment(_jour_mois(ligne["dateNotification"]))],
    ]


def _cellules_ao(ligne: dict) -> list[list[dict]]:
    avis = [_fragment("Avis", ligne["urlAvis"])] if ligne["urlAvis"] else []
    return [
        avis,
        [_fragment(_objet_et_lot(ligne))],
        _acheteur(ligne),
        [_fragment(ligne["codeCPV"])],
        [_fragment(_jour_mois(ligne["dateLimiteReponse"]))],
        [_fragment(ligne["montantEstime"])],
    ]


def _tableau(jeu: JeuDeDonnees, titre: str, selection: Selection) -> dict | None:
    if not selection.nombre:
        return None
    cellules = _cellules_attribution if jeu is ATTRIBUTIONS else _cellules_ao
    lignes: pl.DataFrame = format_values(selection.lignes)
    return {
        "titre": titre,
        "lignes": [cellules(ligne) for ligne in lignes.iter_rows(named=True)],
        "tronque": selection.lignes.height >= LIMITE_LIGNES,
    }


def _resume(libelles: _Libelles, nouveaux: int, modifies: int) -> str:
    if nouveaux and modifies:
        return (
            f"{nouveaux} {accorder(nouveaux, *libelles.nouveaux)} et "
            f"{modifies} {accorder(modifies, *libelles.modifies_court)}"
        )
    if nouveaux:
        return f"{nouveaux} {accorder(nouveaux, *libelles.nouveaux)}"
    return f"{modifies} {accorder(modifies, *libelles.modifies)}"


def rendre_alerte(
    nom: str,
    token: str,
    jeu: JeuDeDonnees,
    nouveaux: Selection,
    modifies: Selection,
) -> tuple[str, str, str]:
    """(objet, html, texte) de l'email d'alerte de la vue `nom`."""
    libelles = _LIBELLES_ATTRIBUTIONS if jeu is ATTRIBUTIONS else _LIBELLES_AO
    resume = _resume(libelles, nouveaux.nombre, modifies.nombre)
    tableaux = [
        tableau
        for tableau in (
            _tableau(jeu, libelles.titre_nouveaux, nouveaux),
            _tableau(jeu, libelles.titre_modifies, modifies),
        )
        if tableau
    ]
    contexte = {
        "nom": nom,
        "url_vue": build_view_url(nom, token),
        "url_compte": f"https://{DOMAIN_NAME}/compte/vues",
        "resume": resume,
        "entetes": libelles.entetes,
        "tableaux": tableaux,
    }
    return (
        f"{resume} pour la vue {nom}",
        _ENV_HTML.get_template("alerte.html.j2").render(contexte),
        _ENV_MD.get_template("alerte.md.j2").render(contexte),
    )
