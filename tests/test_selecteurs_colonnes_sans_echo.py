"""Le liage store ⇄ cases sur les autres sélecteurs de colonnes (#139).

Aucune de ces deux pages n'a aujourd'hui de second écrivain de son store, donc
l'écho n'y écrase rien — le bug de #139 ne les touche pas. Mais il part quand
même à chaque chargement : un aller-retour serveur pour rien, et la course
réapparaîtrait le jour où un second écrivain serait ajouté (des vues
sauvegardées étendues à /acheteur, par exemple).

Comme pour le Tableau, les cases ne sont plus alimentées que par l'ouverture de
leur modale.
"""

from pathlib import Path

import pytest

# (module, id des cases, id de la modale, id du store)
SELECTEURS = [
    ("acheteur", "acheteur_column_list", "acheteur_columns", "acheteur-hidden-columns"),
    (
        "titulaire",
        "titulaire_column_list",
        "titulaire_columns",
        "titulaire-hidden-columns",
    ),
]


def _declaration(module: str, cases: str) -> str:
    """Le bloc @callback qui produit `<cases>.selectedRows`.

    Lu dans la source plutôt que dans dash._callback.GLOBAL_CALLBACK_MAP :
    cette table est un état global que d'autres tests vident en cours de
    session.
    """
    source = Path(f"src/pages/{module}.py").read_text()
    sortie = f'Output("{cases}", "selectedRows")'
    debut = source.rindex("@callback", 0, source.index(sortie))
    return source[debut : source.index("def ", debut)]


@pytest.mark.parametrize("module,cases,modale,store", SELECTEURS)
def test_les_cases_sont_alimentees_par_la_modale(module, cases, modale, store):
    assert f'Input("{modale}", "is_open")' in _declaration(module, cases)


@pytest.mark.parametrize("module,cases,modale,store", SELECTEURS)
def test_aucun_declencheur_permanent(module, cases, modale, store):
    """Ni le store, ni le miroir de ses colonnes masquées sur la table, ne
    doivent déclencher les cases : c'est ce qui crée l'écho au chargement."""
    declaration = _declaration(module, cases)

    assert f'Input("{store}", "data")' not in declaration
    assert '"hidden_columns"' not in declaration


# (module, id des cases, page du champ de recherche du sélecteur)
RECHERCHES = [
    ("acheteur", "acheteur_column_list", "acheteur"),
    ("titulaire", "titulaire_column_list", "titulaire"),
]


@pytest.mark.parametrize("module,cases,page", RECHERCHES)
def test_louverture_de_la_modale_vide_la_recherche(module, cases, page):
    """La modale démonte la grille à la fermeture : à la réouverture, la grille
    recréée n'a plus de filtre rapide. Le champ de recherche doit être vidé
    avec elle, sinon il affiche un filtre qui ne s'applique plus (#141)."""
    from dash import no_update

    declaration = _declaration(module, cases)
    assert (
        f'Output({{"type": "column-search", "page": "{page}"}}, "value")' in declaration
    )

    cb = _module(module).update_checkboxes_from_hidden_columns
    # La fiche acheteur lit aussi le jeu de son menu.
    jeu = ("attributions",) if module == "acheteur" else ()
    coches, recherche = cb(True, [], *jeu)
    assert "ids" in coches  # les cases sont bien alimentées à l'ouverture
    assert recherche == ""
    assert cb(False, [], *jeu) == (no_update, no_update)


# Garde anti-écho du callback « cases → store » (#141). Poser `selectedRows`
# depuis le serveur à l'ouverture de la modale fait réémettre `selectedRows`
# par AG Grid : si l'état qu'il en déduit est celui du store, rien ne doit être
# réécrit (sinon l'écho redevient une écriture concurrente, cf. #139).

# (module, page de get_default_hidden_columns)
PAGES_DU_STORE = [
    ("tableau", "tableau"),
    ("acheteur", "acheteur"),
    ("titulaire", "titulaire"),
]


def _module(nom):
    import importlib

    from src.app import app  # noqa: F401  (instancie Dash avant les pages)

    return importlib.import_module(f"src.pages.{nom}")


def _colonnes():
    from src.datasets import ATTRIBUTIONS, colonnes_grille

    return colonnes_grille(ATTRIBUTIONS)


def _lignes_cochees(masquees):
    """Les lignes telles qu'AG Grid les réémet (dict complet par ligne)."""
    return [
        {"id": c, "name": f"titre {c}", "description": "…"}
        for c in _colonnes()
        if c not in masquees
    ]


def _cases_vers_store(module):
    """update_hidden_columns_from_checkboxes, ramené à (lignes, liste) → liste.

    Le Tableau et la fiche acheteur rangent leurs colonnes masquées par jeu
    (`{cle: [colonnes]}`) et lisent le jeu affiché (`persistence` de la grille
    du Tableau, menu de la fiche) : on les appelle sur les attributions, avec
    un store à l'ancien format liste, lu comme le leur."""
    from dash import no_update

    cb = _module(module).update_hidden_columns_from_checkboxes
    jeu = {"tableau": True, "acheteur": "attributions"}
    if module not in jeu:
        return cb

    def _par_jeu(lignes, store):
        resultat = cb(lignes, store, jeu[module])
        return resultat if resultat is no_update else resultat["attributions"]

    return _par_jeu


@pytest.mark.parametrize("module,page", PAGES_DU_STORE)
def test_selection_identique_au_store_nest_pas_reecrite(module, page):
    from dash import no_update

    colonnes = _colonnes()
    masquees = [colonnes[1], colonnes[3]]
    # Ordre différent : la comparaison porte sur l'ensemble, pas sur la liste.
    store = [colonnes[3], colonnes[1]]

    resultat = _cases_vers_store(module)(_lignes_cochees(masquees), store)

    assert resultat is no_update


@pytest.mark.parametrize("module,page", PAGES_DU_STORE)
def test_store_vide_compare_au_defaut_de_la_page(module, page):
    from dash import no_update

    from src.datasets import ATTRIBUTIONS
    from src.utils.table import get_default_hidden_columns

    colonnes = _colonnes()
    defaut = get_default_hidden_columns(ATTRIBUTIONS, page)
    assert defaut and len(defaut) < len(colonnes), (
        "défaut trivial : rien ne serait testé"
    )
    cb = _cases_vers_store(module)

    # Sélection = colonnes visibles par défaut : écho, rien à écrire.
    assert cb(_lignes_cochees(defaut), None) is no_update
    # Toute autre sélection est un vrai choix de l'utilisateur.
    autre = [c for c in colonnes if c not in defaut][:1]
    assert cb(_lignes_cochees(autre), None) == autre


@pytest.mark.parametrize("module,page", PAGES_DU_STORE)
def test_selection_differente_ecrit_la_nouvelle_liste(module, page):
    colonnes = _colonnes()

    cb = _cases_vers_store(module)

    assert cb(_lignes_cochees([colonnes[0]]), [colonnes[1]]) == [colonnes[0]]
    # Tout décocher est un choix explicite : toutes les colonnes masquées.
    assert cb([], [colonnes[1]]) == colonnes
    # Tout cocher depuis un store non vide : plus rien de masqué.
    assert cb(_lignes_cochees([]), [colonnes[1]]) == []
