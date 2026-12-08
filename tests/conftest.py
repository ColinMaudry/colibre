import datetime
import os
import shutil
from pathlib import Path

import polars as pl
import pytest
from selenium.webdriver.chrome.options import Options

_TEST_DATA = [
    {
        "uid": "1",
        "id": "1",
        "acheteur_nom": "ACHETEUR 1",
        "acheteur_id": "123",
        "titulaire_nom": "TITULAIRE 1",
        "titulaire_id": "345",
        "montant": 10,
        # Montant retenu par les cards de l'observatoire et par le filtre
        # montant du tableau de bord (cf. OBSERVATOIRE_CARDS_COLUMNS) : les
        # cards le projettent sans garde, la colonne est donc obligatoire.
        "montant_rationalise": 10,
        "dateNotification": datetime.date(2025, 1, 1),
        "codeCPV": "71600000",
        "donneesActuelles": True,
        "acheteur_departement_code": "75",
        "acheteur_departement_nom": "Paris",
        "acheteur_commune_nom": "Paris",
        "titulaire_departement_code": "35",
        "titulaire_departement_nom": "Ille-et-Vilaine",
        "titulaire_commune_nom": "Rennes",
        "titulaire_distance": 10,
        "titulaire_typeIdentifiant": "SIRET",
        "objet": "Objet test",
        "dureeRestanteMois": 12,
        "lieuExecution_code": "75001",
        "sourceFile": "test.xml",
        "sourceDataset": "test_dataset",
        "datePublicationDonnees": datetime.date(2025, 1, 1),
        "considerationsSociales": "",
        "considerationsEnvironnementales": "",
        "type": "Marché",
        "acheteur_categorie": "Collectivité",
        "titulaire_categorie": "PME",
    }
]
_PARQUET_PATH = Path(os.path.abspath("tests/test.parquet"))


def _ligne_ao(
    uid: str,
    lot_id: str,
    acheteur_id: str | None,
    acheteur_nom: str | None,
    statut: str,
    date_publication: datetime.date,
    date_limite: datetime.datetime | None,
    techniques: list[str],
    rectifie: bool,
    url_avis: str,
) -> dict:
    """Une ligne d'appel d'offres de test ; voir `_TEST_DATA_AO`."""
    localisation = {
        "123": ("75", "Paris", "Paris"),
        "999": ("35", "Ille-et-Vilaine", "Rennes"),
    }.get(acheteur_id, (None, None, None))
    return {
        "uid": uid,
        "id": uid.split("_")[1],
        "lotId": lot_id,
        "acheteur_id": acheteur_id,
        "acheteur_nom": acheteur_nom,
        "statut": statut,
        "datePublicationInitiale": date_publication,
        "dateLimiteReponse": date_limite,
        "techniques": techniques,
        "rectifie": rectifie,
        "urlAvis": url_avis,
        "objet": f"Objet AO {uid}",
        "lotIntitule": f"Lot {lot_id}",
        "sourceDataset": uid.split("_")[0],
        "sourceFile": "test.xml",
        "acheteur_departement_code": localisation[0],
        "acheteur_departement_nom": localisation[1],
        "acheteur_commune_nom": localisation[2],
        "type": "Services",
        "procedure": "Procédure adaptée",
        "montantEstime": 1000.0,
        "codeCPV": "71600000",
    }


_UTC = datetime.timezone.utc
_URL_BOAMP_24_1 = 'https://www.boamp.fr/pages/avis/?q=idweb:"24-1"'
_TEST_DATA_AO = [
    _ligne_ao(
        "boamp_24-1_1",
        "1",
        "123",
        "ACHETEUR 1",
        "ouvert",
        datetime.date(2026, 11, 1),
        datetime.datetime(2026, 11, 19, 23, 30, tzinfo=_UTC),
        ["Accord-cadre", "SAD"],
        True,
        _URL_BOAMP_24_1,
    ),
    _ligne_ao(
        "boamp_24-1_2",
        "2",
        "123",
        "ACHETEUR 1",
        "clos",
        datetime.date(2026, 11, 1),
        datetime.datetime(2026, 11, 10, 10, 0, tzinfo=_UTC),
        [],
        False,
        _URL_BOAMP_24_1,
    ),
    _ligne_ao(
        "joue_100-2026_0",
        "0",
        "999",
        None,
        "ouvert",
        datetime.date(2026, 10, 15),
        datetime.datetime(2026, 12, 1, 12, 0, tzinfo=_UTC),
        [],
        False,
        "https://ted.europa.eu/fr/notice/-/detail/100-2026",
    ),
    _ligne_ao(
        "boamp_24-3_0",
        "0",
        None,
        "Mairie sans SIRET",
        "clos",
        datetime.date(2025, 6, 1),
        None,
        [],
        False,
        'https://www.boamp.fr/pages/avis/?q=idweb:"24-3"',
    ),
]
# Types du parquet publié : sans `schema_overrides`, Polars ne saurait pas
# typer les listes vides ni les colonnes entièrement nulles.
_TEST_DATA_AO_TYPES = {
    "dateLimiteReponse": pl.Datetime("us", "UTC"),
    "datePublicationInitiale": pl.Date,
    "techniques": pl.List(pl.String),
    "rectifie": pl.Boolean,
}
_AO_PARQUET_PATH = Path(os.path.abspath("tests/test_ao.parquet"))

# Base DuckDB de test ISOLÉE : src.db lit le chemin via DUCKDB_PATH (défaut
# ./colibre.duckdb). On la place dans tests/ pour ne JAMAIS toucher au colibre.duckdb
# de dev/prod — plus besoin de sauvegarder/restaurer. Le nom colibre.duckdb
# est couvert par le motif **/colibre.duckdb ajouté au .gitignore.
_DB_PATH = Path(os.path.abspath("tests/colibre.duckdb"))
os.environ["DUCKDB_PATH"] = str(_DB_PATH)

# Schéma déterministe et hors-ligne : on COPIE le fixture committé vers un cache
# de test jetable (nom schema.cache.json déjà gitignoré) et on pointe
# DATA_SCHEMA_CACHE dessus. Ainsi, toute écriture du cache par le code testé ne
# mute pas tests/schema.fixture.json (versionné). DATA_SCHEMA_PATH est retiré
# pour désactiver toute récupération distante.
_SCHEMA_FIXTURE = Path(os.path.abspath("tests/schema.fixture.json"))
_SCHEMA_CACHE = Path(os.path.abspath("tests/schema.cache.json"))
shutil.copyfile(_SCHEMA_FIXTURE, _SCHEMA_CACHE)
os.environ["DATA_SCHEMA_CACHE"] = str(_SCHEMA_CACHE)
os.environ.pop("DATA_SCHEMA_PATH", None)

# Même principe pour le schéma des appels d'offres.
_SCHEMA_AO_FIXTURE = Path(os.path.abspath("tests/schema_ao.fixture.json"))
_SCHEMA_AO_CACHE = Path(os.path.abspath("tests/schema_ao.cache.json"))
shutil.copyfile(_SCHEMA_AO_FIXTURE, _SCHEMA_AO_CACHE)
os.environ["DATA_AO_SCHEMA_CACHE"] = str(_SCHEMA_AO_CACHE)
os.environ.pop("DATA_AO_SCHEMA_PATH", None)

# Base users partagée par les tests qui démarrent l'app complète (Selenium) :
# on COPIE le fixture committé vers une base jetable (users.runtime.sqlite,
# gitignorée) et on pointe USERS_DB_PATH dessus. Ainsi, toute écriture faite
# pendant les tests (comptes créés, vues sauvegardées, etc.) ne mute pas
# tests/users.test.sqlite (versionné, partagé pour toute la suite).
_USERS_DB_FIXTURE = Path(os.path.abspath("tests/users.test.sqlite"))
_USERS_DB_RUNTIME = Path(os.path.abspath("tests/users.runtime.sqlite"))
shutil.copyfile(_USERS_DB_FIXTURE, _USERS_DB_RUNTIME)
os.environ["USERS_DB_PATH"] = str(_USERS_DB_RUNTIME)


def _cleanup_db_artifacts() -> None:
    for artifact in (
        _DB_PATH,
        _DB_PATH.with_suffix(".duckdb.tmp"),
        _DB_PATH.with_suffix(".duckdb.lock"),
    ):
        if artifact.exists():
            artifact.unlink()


# Runs at conftest import, before test modules import src.db (which builds the
# DuckDB at import time depuis DUCKDB_PATH). Garantit un parquet de test frais et
# une base de test vierge (reconstruite à partir des données de test).
pl.DataFrame(_TEST_DATA).write_parquet(_PARQUET_PATH)
_ao_frame = pl.DataFrame(_TEST_DATA_AO, schema_overrides=_TEST_DATA_AO_TYPES)
# `_load_ao_frame` (src/db.py) supprime `acheteur_id_source` à la lecture du
# parquet des AO : la colonne doit y figurer, comme dans le parquet publié,
# sans que les lignes de `_TEST_DATA_AO` aient à la porter.
if "acheteur_id_source" not in _ao_frame.columns:
    _ao_frame = _ao_frame.with_columns(
        pl.lit(None, dtype=pl.String).alias("acheteur_id_source")
    )
_ao_frame.write_parquet(_AO_PARQUET_PATH)
_cleanup_db_artifacts()


@pytest.fixture(scope="session", autouse=True)
def test_data():
    yield str(_PARQUET_PATH)
    # Teardown : on nettoie la base de test isolée (jamais le decp.duckdb de dev).
    _cleanup_db_artifacts()


@pytest.fixture(autouse=True)
def _suivi_hors_callback(request, monkeypatch):
    """Les callbacks appelés directement (hors contexte Dash) émettent un
    événement de suivi via `set_props`, qui exige un contexte de callback.
    On le neutralise ; un test qui veut capturer les événements remplace à
    nouveau `src.utils.suivi.set_props`. Les tests navigateur gardent le vrai
    `set_props`, le serveur Dash tournant dans le même processus."""
    if "dash_duo" not in request.fixturenames:
        monkeypatch.setattr("src.utils.suivi.set_props", lambda *a, **kw: None)


def pytest_collection_modifyitems(items):
    """Marque `selenium` tout test qui demande un navigateur.

    Le marqueur se déduit de la présence de la fixture `dash_duo` plutôt que
    d'être annoté à la main : un nouveau test navigateur est donc désélectionné
    de la suite courte sans que personne ait à y penser, et il n'y a pas de
    liste à tenir à jour. Voir `markers` et `addopts` dans pyproject.toml.
    """
    for item in items:
        if "dash_duo" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.selenium)


def pytest_setup_options():
    """Options Chrome pour les tests d'intégration Selenium.

    dash.testing n'utilise PAS une fixture `chrome_options` (contrairement à
    pytest-selenium) : il appelle ce hook `pytest_setup_options`. C'est donc le
    seul point d'entrée qui a réellement un effet. On force `--headless=new`
    pour qu'aucune fenêtre Chrome ne s'ouvre pendant les tests. Le dossier de
    téléchargement, `--no-sandbox`, `--disable-gpu` et `--disable-dev-shm-usage`
    sont déjà gérés par dash.testing.browser.
    """
    options = Options()
    options.add_argument("--headless=new")
    # 1600px de large : le marches_table est large (défilement horizontal) ; un
    # viewport étroit laisse les colonnes de droite hors champ → éléments non
    # interactifs pour Selenium.
    options.add_argument("--window-size=1600,1200")
    return options


@pytest.fixture
def compte_abonne(monkeypatch):
    """Un compte vérifié, abonné via `TOUS_ABONNES` (comme en production pendant
    la période d'accès gratuit), sans passer par la base d'abonnements."""
    from werkzeug.security import generate_password_hash

    from src.auth import db as auth_db
    from tests._selenium_compte import EMAIL, MOT_DE_PASSE

    monkeypatch.setattr("src.utils.TOUS_ABONNES", True)

    row = auth_db.get_user_by_email(EMAIL)
    if row is None:
        user_id = auth_db.create_user(EMAIL, generate_password_hash(MOT_DE_PASSE))
    else:
        user_id = row["id"]
        auth_db.update_password_hash(user_id, generate_password_hash(MOT_DE_PASSE))
    auth_db.set_email_verified(user_id)
    return user_id


@pytest.fixture
def compte_sans_abonnement(monkeypatch, compte_abonne):
    """Le même compte vérifié et connecté, mais sans accès d'abonné : c'est
    bien TOUS_ABONNES (ou un abonnement) qui ouvre les fonctionnalités, pas le
    simple fait d'avoir un compte."""
    monkeypatch.setattr("src.utils.TOUS_ABONNES", False)
    monkeypatch.setattr("src.subscriptions.db.has_access", lambda _uid: False)
    return compte_abonne


# Cinq graphies de « Maîtrise d'œuvre » (#147), dont une avec l'apostrophe
# typographique, qui est celle de la quasi-totalité des données de production.
OBJETS_MAITRISE = [
    "Maîtrise d'œuvre",
    "maitrise d'œuvre",
    "maîtrise d'oeuvre",
    "MAÎTRISE D'ŒUVRE",
    "Maîtrise d’œuvre",
]


@pytest.fixture
def objets_maitrise():
    """Les cinq graphies, triées comme le renvoient les tests de filtre."""
    return sorted(OBJETS_MAITRISE)


@pytest.fixture
def con_objets():
    """DuckDB en mémoire avec la table `attributions` des tests de filtre sur `objet` :
    les cinq graphies, deux objets sans rapport, un NULL et une chaîne vide.
    Les colonnes normalisées sont calculées comme au build
    (`normalize_text_sql`). Les noms d'organismes sont en casse normale avec
    accents : le format désormais en production (#150)."""
    import duckdb

    from src.utils.text_normalization import normalize_text_sql

    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE attributions (objet VARCHAR, objet_normalise VARCHAR, "
        "acheteur_nom VARCHAR, acheteur_nom_normalise VARCHAR, "
        "titulaire_nom VARCHAR, titulaire_nom_normalise VARCHAR, "
        '"dateNotification" DATE)'
    )
    objets = [*OBJETS_MAITRISE, "Travaux de voirie", "Éclairage public", None, ""]
    con.executemany(
        "INSERT INTO attributions "
        '(objet, acheteur_nom, titulaire_nom, "dateNotification") '
        "VALUES (?, 'Nîmes Métropole', 'Fréjus SARL', DATE '2025-06-01')",
        [(objet,) for objet in objets],
    )
    con.execute(
        f"UPDATE attributions SET objet_normalise = {normalize_text_sql('objet')}"
    )
    con.execute(
        "UPDATE attributions SET acheteur_nom_normalise = "
        f"{normalize_text_sql('acheteur_nom')}"
    )
    con.execute(
        "UPDATE attributions SET titulaire_nom_normalise = "
        f"{normalize_text_sql('titulaire_nom')}"
    )
    return con


_LIGNES_BOOLEENS = [
    ("Travaux de béton", "Clause sociale, Critère social", "2024-03-01"),
    ("Béton et ciment", None, "2023-06-01"),
    ("Béton ou ciment au choix", None, "2023-06-01"),
    ("Fourniture de ciment", None, "2023-06-01"),
    ("Brique et béton", None, "2023-06-01"),
    ("Ciment et brique", None, "2023-06-01"),
    ("Entretien des espaces verts", None, "2023-06-01"),
    ("Travaux de construction", None, "2023-06-01"),
    ("Travaux de voirie", "Critère social", "2023-06-01"),
    ("Conseil en étude de marché", None, "2023-06-01"),
    ("Conseil juridique", "Clause sociale", "2025-01-01"),
    ("Maintenance sur site", None, "2023-06-01"),
    ("Site de maintenance", None, "2023-06-01"),
    ("Maîtrise d’œuvre", None, "2023-06-01"),
    ("Réseau OUEST", None, "2023-06-01"),
    ("Prix 3+4", None, "2023-06-01"),
    ("x' OR 1=1 --", None, "2023-06-01"),
    (None, None, "2023-06-01"),
    ("", None, "2023-06-01"),
]


@pytest.fixture
def con_booleens():
    """DuckDB en mémoire avec la table `attributions` des tests de filtres booléens
    (#97) : 17 objets non vides, un NULL et une chaîne vide. `objet_normalise`
    est calculée comme au build (`normalize_text_sql`)."""
    import duckdb

    from src.utils.text_normalization import normalize_text_sql

    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE attributions (objet VARCHAR, objet_normalise VARCHAR, "
        '"considerationsSociales" VARCHAR, "dateNotification" DATE)'
    )
    con.executemany(
        'INSERT INTO attributions (objet, "considerationsSociales", "dateNotification") '
        "VALUES (?, ?, CAST(? AS DATE))",
        _LIGNES_BOOLEENS,
    )
    con.execute(
        f"UPDATE attributions SET objet_normalise = {normalize_text_sql('objet')}"
    )
    return con


@pytest.fixture
def sans_abonnement(monkeypatch):
    """Callbacks appelés hors requête : pas d'utilisateur courant, donc pas
    d'abonnement (#97). À demander explicitement (usefixtures)."""
    import src.app  # noqa: F401  (les pages exigent l'app Dash instanciée)
    from src.pages import acheteur, observatoire, tableau, titulaire
    from src.utils import entity_grid

    for module in (tableau, observatoire, acheteur, titulaire, entity_grid):
        monkeypatch.setattr(
            module, "current_user_has_subscription", lambda: False, raising=True
        )


@pytest.fixture(scope="module")
def flask_app():
    """Flask app minimale avec SimpleCache pour que @cache.memoize()
    fonctionne en test (même pattern que tests/test_grid.py)."""
    from flask import Flask

    from src.utils.cache import cache

    app = Flask(__name__)
    cache.init_app(app, config={"CACHE_TYPE": "SimpleCache"})
    return app


@pytest.fixture
def reset_cache(flask_app):
    """Cache vidé et contexte applicatif actif ; à demander via usefixtures."""
    from src.utils.cache import cache

    with flask_app.app_context():
        try:
            cache.clear()
        except (RuntimeError, AttributeError):
            pass
        yield


@pytest.fixture
def observatoire_mod():
    from src.app import app  # noqa: F401  (instancie Dash avant les pages)
    from src.pages import observatoire

    return observatoire


@pytest.fixture
def tableau_mod():
    from src.app import app  # noqa: F401  (instancie Dash avant les pages)
    from src.pages import tableau

    return tableau
