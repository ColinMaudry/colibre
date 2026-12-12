import fcntl
import os
import re
from pathlib import Path
from time import sleep
from typing import TYPE_CHECKING

import duckdb
import polars as pl
import polars.selectors as cs
from polars.exceptions import ComputeError

from src.utils import get_last_modified, logger
from src.utils.text_normalization import NORMALIZED_COLUMNS, normalize_text_sql

if TYPE_CHECKING:
    from src.datasets import JeuDeDonnees

# Format accepté par DuckDB pour memory_limit, ex. « 2GB », « 512MiB ».
# Validé plutôt qu'interpolé tel quel : SET n'accepte pas de paramètre lié.
_MEMORY_LIMIT_RE = re.compile(r"^\d+(\.\d+)?\s*(B|[KMGT]B|[KMGT]iB)$", re.IGNORECASE)


def configure_connection(conn: duckdb.DuckDBPyConnection) -> None:
    """Borne les ressources de l'instance DuckDB de ce processus.

    Les défauts DuckDB (`threads` = tous les cœurs, `memory_limit` = 80 % de la
    RAM) s'appliquent **par processus** et ignorent les limites cgroup. Avec
    plusieurs workers gunicorn, chaque processus croit donc disposer de la
    machine entière, ce qui mène à la sursouscription CPU et à l'OOM kill.

    Ces réglages valent pour l'instance, pas par requête : les curseurs rendus
    par `get_cursor()` partagent le même ordonnanceur. Le plafond CPU d'un
    conteneur vaut donc `workers × DUCKDB_THREADS`.

    Sans variable d'environnement, les défauts DuckDB sont préservés (on ne
    change pas le comportement d'un déploiement existant), mais l'absence de
    bornage est signalée dans les logs.
    """
    threads = os.getenv("DUCKDB_THREADS", "").strip()
    memory_limit = os.getenv("DUCKDB_MEMORY_LIMIT", "").strip()

    if threads:
        conn.execute(f"SET threads = {int(threads)}")
    if memory_limit:
        if not _MEMORY_LIMIT_RE.match(memory_limit):
            raise ValueError(
                f"DUCKDB_MEMORY_LIMIT invalide : {memory_limit!r} "
                "(format attendu, ex. « 2GB » ou « 512MiB »)"
            )
        conn.execute(f"SET memory_limit = '{memory_limit}'")

    if not threads or not memory_limit:
        # DuckDB 2.0 : un résultat non entièrement consommé (fetchone) bloque
        # toute opération suivante sur la même connexion (ex. sql() dans
        # load_schema) -> on consomme tout avec fetchall().
        actuel_threads = conn.execute("SELECT current_setting('threads')").fetchall()[
            0
        ][0]
        actuel_memoire = conn.execute(
            "SELECT current_setting('memory_limit')"
        ).fetchall()[0][0]
        logger.warning(
            "DuckDB non borné (DUCKDB_THREADS / DUCKDB_MEMORY_LIMIT) : ce processus "
            f"utilisera jusqu'à {actuel_threads} threads et {actuel_memoire}. "
            "Ces limites s'appliquent par worker : à définir en production."
        )


def schema_est_perime(db_path: Path) -> bool:
    """La base existante a-t-elle été construite avec un schéma dépassé ?

    Incident du 2026-07-30 : #128 a ajouté la colonne `nb_marches` aux tables
    d'organismes sans toucher au parquet source. `should_rebuild` ne comparant
    que les dates, la production a gardé sa base à l'ancien schéma et les pages
    d'index ont répondu 500 jusqu'au rafraîchissement quotidien du parquet.

    On compare donc aussi la version du schéma écrite dans la base. Une base
    antérieure à ce mécanisme n'a pas la table `schema_version` : elle est
    considérée périmée, ce qui provoque une reconstruction unique au premier
    démarrage après déploiement.
    """
    try:
        with duckdb.connect(str(db_path), read_only=True) as c:
            version = c.execute("SELECT version FROM schema_version").fetchone()[0]
    except (duckdb.Error, TypeError):
        logger.info("Version de schéma illisible dans la base : reconstruction.")
        return True
    if version != SCHEMA_VERSION:
        logger.info(
            "Schéma de la base en version %s, code en version %s : reconstruction.",
            version,
            SCHEMA_VERSION,
        )
        return True
    return False


def should_rebuild(db_path: Path, parquet_paths: list[str]) -> bool:
    db_path = Path(db_path)
    if not db_path.exists():
        logger.info("Fichier DuckDB inexistant.")
        return True
    # Avant toute considération de fraîcheur : une base au mauvais schéma est
    # inutilisable par le code courant, quels que soient l'environnement et
    # l'âge du parquet. Ce test précède donc le raccourci `dev`.
    if schema_est_perime(db_path):
        return True
    dev = os.getenv("DEVELOPMENT", "False").lower() == "true"
    force = os.getenv("REBUILD_DUCKDB", "False").lower() == "true"
    if dev and not force:
        return False
    db_mtime = db_path.stat().st_mtime
    for parquet_path in parquet_paths:
        if get_last_modified(parquet_path) > db_mtime:
            logger.info(f"Parquet plus récent que la base : {parquet_path}")
            return True
    logger.info("Aucun parquet plus récent que la base.")
    return False


def _scan_parquet(parquet_path: str) -> pl.LazyFrame:
    if not (parquet_path.startswith("http")):
        assert os.path.exists(parquet_path)
    try:
        return pl.scan_parquet(str(parquet_path))
    except ComputeError:
        logger.info("Lecture du parquet échouée, nouvelle tentative dans 10s...")
        sleep(10)
        return pl.scan_parquet(str(parquet_path))


def _booleens_en_oui_non(lff: pl.LazyFrame) -> pl.LazyFrame:
    """true → "oui", false → "non"."""
    return lff.with_columns(
        pl.col(cs.Boolean)
        .cast(pl.String)
        .str.replace("true", "oui")
        .str.replace("false", "non")
    )


def _remplacer_nom_inconnu(lff: pl.LazyFrame, col: str) -> pl.LazyFrame:
    """Remplace un nom nul par « [Inconnu de l'INSEE (<id>)] », si l'id est connu."""
    id_col = col.replace("_nom", "_id")
    return lff.with_columns(
        pl.when(pl.col(col).is_null() & pl.col(id_col).is_not_null())
        .then(
            pl.concat_str(
                [
                    pl.lit("[Inconnu de l'INSEE ("),
                    pl.col(id_col).cast(pl.String),
                    pl.lit(")]"),
                ]
            )
        )
        .otherwise(pl.col(col))
        # .alias(col) explicite : avec .name.keep(), Polars nomme le résultat
        # d'après id_col (référencé dans concat_str), ce qui écrasait la
        # colonne *_id et laissait *_nom inchangé au lieu de l'inverse.
        .alias(col)
    )


def _load_attributions_frame(parquet_path: str) -> pl.DataFrame:
    """Lit le parquet des attributions et applique les transformations par ligne."""
    lff = _scan_parquet(parquet_path)
    lff = lff.sort(by=["dateNotification", "uid"], descending=True, nulls_last=True)
    lff = lff.filter(pl.col("donneesActuelles")).drop("donneesActuelles")
    lff = _booleens_en_oui_non(lff)
    for col in ["acheteur_nom", "titulaire_nom"]:
        lff = _remplacer_nom_inconnu(lff, col)
    return lff.collect()


def _load_ao_frame(parquet_path: str) -> pl.DataFrame:
    """Lit le parquet des appels d'offres et applique les transformations par
    ligne, pour que les colonnes soient des chaînes, des nombres ou des
    `pl.Date`, comme dans les attributions."""
    lff = _scan_parquet(parquet_path)
    lff = lff.drop("acheteur_id_source")
    lff = lff.sort(
        by=["datePublicationInitiale", "uid"], descending=True, nulls_last=True
    )
    lff = _booleens_en_oui_non(lff)
    # Même forme que `techniques` dans les attributions : les filtres texte
    # s'appliquent tels quels.
    lff = lff.with_columns(cs.by_dtype(pl.List(pl.String)).list.join(", "))
    # Jour de la date limite à l'heure de Paris ; l'heure reste lisible dans
    # l'avis.
    lff = lff.with_columns(
        pl.col("dateLimiteReponse").dt.convert_time_zone("Europe/Paris").dt.date()
    )
    lff = _remplacer_nom_inconnu(lff, "acheteur_nom")
    return lff.collect()


# Version du schéma des tables dérivées, écrite dans la base à sa construction
# et vérifiée au démarrage par `schema_est_perime`.
#
# À INCRÉMENTER dès qu'une définition de table change ci-dessous. Sans cela,
# une base déjà construite garde son ancien schéma tant que le parquet source
# n'a pas changé, et le code neuf plante dessus — c'est ce qui a mis les pages
# d'index en 500 en production le 2026-07-30 (colonne `nb_marches` ajoutée par
# #128, parquet inchangé, donc aucune reconstruction déclenchée).
#
#   1 : schéma d'origine
#   2 : #128 ajoute nb_marches à acheteurs_departement et titulaires_departement
#   3 : #147 ajoute objet_normalise à decp
#   4 : #150 ajoute acheteur_nom_normalise et titulaire_nom_normalise à decp
#   5 : #152 renomme decp en attributions, ajoute appels_doffres
SCHEMA_VERSION = 5

# Colonnes techniques précalculées à la construction (#147). Elles servent aux
# filtres, jamais à l'affichage : `load_schema` (donc `jeu.schema`) ne les
# contient pas, donc ni les grilles, ni les exports, ni l'API ne les voient.
_TECHNICAL_COLUMNS = set(NORMALIZED_COLUMNS.values())


def load_schema(c: duckdb.DuckDBPyConnection, table: str) -> pl.Schema:
    """Schéma visible de `table`, sans les colonnes techniques.

    Filtré côté Python plutôt qu'avec `SELECT * EXCLUDE (...)` : si la
    reconstruction échoue et que `_ensure_database` réutilise une ancienne base
    sans ces colonnes, `EXCLUDE` d'une colonne absente lèverait une erreur à
    l'import et ferait tomber tout le site, pas seulement les filtres Objet.
    """
    # DuckDB 2.0 : .pl() n'existe plus sur execute() -> API relation (sql).
    full = c.sql(f"SELECT * FROM {table} LIMIT 0").pl().schema
    return pl.Schema({n: t for n, t in full.items() if n not in _TECHNICAL_COLUMNS})


# Extraites en constantes de module (plutôt qu'inline dans build_database)
# pour que tests/seo/test_tables_nb_marches.py puisse exécuter cette logique
# de regroupement contre une table `attributions` synthétique, sans dépendre du jeu
# de données partagé de tests/conftest.py (qui ne contient qu'une ligne et ne
# peut donc pas mettre en évidence un bug de duplication par graphie de nom).
SQL_ACHETEURS_DEPARTEMENT = (
    "CREATE TABLE acheteurs_departement AS "
    "SELECT acheteur_id, any_value(acheteur_nom) AS acheteur_nom, "
    "acheteur_departement_code, COUNT(DISTINCT uid) AS nb_marches "
    "FROM attributions GROUP BY acheteur_id, acheteur_departement_code "
    "ORDER BY nb_marches DESC, acheteur_id"
)

SQL_TITULAIRES_DEPARTEMENT = (
    "CREATE TABLE titulaires_departement AS "
    "SELECT titulaire_id, any_value(titulaire_nom) AS titulaire_nom, "
    "titulaire_departement_code, COUNT(DISTINCT uid) AS nb_marches "
    "FROM attributions GROUP BY titulaire_id, titulaire_departement_code "
    "ORDER BY nb_marches DESC, titulaire_id"
)


def _create_table(
    w: duckdb.DuckDBPyConnection, table: str, frame: pl.DataFrame, db_path: Path
) -> None:
    """Crée `table` à partir de `frame`, avec les colonnes normalisées de
    `NORMALIZED_COLUMNS` dont la colonne source existe dans `frame`."""
    # Passage par un parquet de staging pour que DuckDB le lise nativement
    # (évite la dépendance à pyarrow pour le transfert Polars → DuckDB).
    staging_parquet = db_path.with_suffix(f".{table}.staging.parquet")
    frame.write_parquet(str(staging_parquet))
    try:
        normalized_columns = "".join(
            f", {normalize_text_sql(col)} AS {name}"
            for col, name in NORMALIZED_COLUMNS.items()
            if col in frame.columns
        )
        w.execute(
            f"CREATE TABLE {table} AS SELECT *{normalized_columns} "
            f"FROM read_parquet('{staging_parquet}')"
        )
    finally:
        if staging_parquet.exists():
            staging_parquet.unlink()


def build_database(db_path: Path) -> None:
    """Build the DuckDB database atomically under an exclusive lock.

    Caller MUST hold the fcntl.flock on the .lock file.
    """
    db_path = Path(db_path)
    tmp_path = db_path.with_suffix(".duckdb.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    attributions_path = os.getenv("DATA_FILE_PARQUET_PATH", "")
    ao_path = os.getenv("DATA_AO_PARQUET_PATH", "")
    logger.info(
        "Construction de la base DuckDB à partir de "
        f"{attributions_path} et {ao_path}..."
    )
    attributions = _load_attributions_frame(attributions_path)
    appels_doffres = _load_ao_frame(ao_path)

    with duckdb.connect(str(tmp_path)) as w:
        _create_table(w, "attributions", attributions, db_path)
        _create_table(w, "appels_doffres", appels_doffres, db_path)
        w.execute(
            "CREATE TABLE acheteurs_marches AS "
            "SELECT DISTINCT uid, objet, acheteur_id FROM attributions "
            "ORDER BY acheteur_id"
        )
        w.execute(
            "CREATE TABLE titulaires_marches AS "
            "SELECT DISTINCT uid, objet, titulaire_id FROM attributions "
            "ORDER BY titulaire_id"
        )
        w.execute(SQL_ACHETEURS_DEPARTEMENT)
        w.execute(SQL_TITULAIRES_DEPARTEMENT)
        # Écrite en dernier : une base interrompue en cours de construction
        # n'aura pas cette table et sera donc reconstruite au démarrage
        # suivant plutôt que d'être prise pour valide.
        w.execute(f"CREATE TABLE schema_version AS SELECT {SCHEMA_VERSION} AS version")

    os.replace(tmp_path, db_path)
    logger.info(f"Base DuckDB construite : {db_path}")


def _base_complete(db_path: Path) -> bool:
    """La base existe et contient les tables des deux jeux de données."""
    if not db_path.exists():
        return False
    try:
        with duckdb.connect(str(db_path), read_only=True) as c:
            tables = {row[0] for row in c.execute("SHOW TABLES").fetchall()}
    except duckdb.Error:
        return False
    return {"attributions", "appels_doffres"} <= tables


def _ensure_database() -> Path:
    db_path = Path(os.getenv("DUCKDB_PATH", "./decp.duckdb"))
    parquet_paths = [
        os.getenv("DATA_FILE_PARQUET_PATH", ""),
        os.getenv("DATA_AO_PARQUET_PATH", ""),
    ]
    lock_path = db_path.with_suffix(".duckdb.lock")
    db_exists = db_path.exists()

    with open(lock_path, "w") as lock_fd:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            if should_rebuild(db_path, parquet_paths):
                build_database(db_path)
            else:
                logger.debug("Base de données déjà disponible et à jour.")
        except Exception as e:
            if db_exists and _base_complete(db_path):
                logger.error(
                    f"Bootstrap données KO ({e}). "
                    f"Réutilisation du DuckDB existant : {db_path}"
                )
            else:
                logger.critical(
                    "Aucune base DuckDB utilisable et reconstruction impossible."
                )
                raise
    return db_path


DB_PATH = _ensure_database()
conn: duckdb.DuckDBPyConnection = duckdb.connect(str(DB_PATH), read_only=True)
configure_connection(conn)


def get_cursor() -> duckdb.DuckDBPyConnection:
    """Return a per-request cursor that shares the process-wide connection."""
    return conn.cursor()


def query_marches(
    jeu: "JeuDeDonnees",
    where_sql: str = "TRUE",
    params: tuple | list = (),
    columns: list[str] | None = None,
    order_by: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> pl.DataFrame:
    """SELECT paramétré sur la table du jeu, renvoyé en Polars.

    `where_sql` and `order_by` are trusted SQL fragments (callers are internal
    code, never user input). `params` values are passed through DuckDB's
    parameter binding. Sans `columns`, toutes les colonnes de `jeu.schema`.
    """
    cols = (
        ", ".join(columns)
        if columns
        else ", ".join(f'"{c}"' for c in jeu.schema.names())
    )
    sql = f"SELECT {cols} FROM {jeu.table} WHERE {where_sql}"
    if order_by:
        sql += f" ORDER BY {order_by}"
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    if offset is not None:
        sql += f" OFFSET {int(offset)}"

    logger.debug("query_marches: " + sql.replace("?", "{}").format(*params))

    # DuckDB 2.0 : .pl() n'existe plus sur execute() -> API relation (sql).
    return get_cursor().sql(sql, params=list(params)).pl()


def count_marches(
    jeu: "JeuDeDonnees", where_sql: str = "TRUE", params: tuple | list = ()
) -> int:
    """Retourne le nombre de lignes correspondant à where_sql."""
    sql = f"SELECT COUNT(*) FROM {jeu.table} WHERE {where_sql}"
    logger.debug("count_marches: " + sql.replace("?", "{}").format(*params))
    # DuckDB 2.0 : un résultat non entièrement consommé bloque la connexion
    # (ResourceInUseException au prochain sql()/execute()) -> fetchall().
    rows = get_cursor().execute(sql, list(params)).fetchall()
    return int(rows[0][0]) if rows else 0


def count_unique_marches(
    jeu: "JeuDeDonnees", where_sql: str = "TRUE", params: tuple | list = ()
) -> int:
    """Nombre d'unités distinctes (marchés, appels d'offres) du jeu
    correspondant à where_sql (cf. `jeu.sql_compte_unique`)."""
    sql = f"SELECT {jeu.sql_compte_unique} FROM {jeu.table} WHERE {where_sql}"
    logger.debug("count_unique_marches: " + sql.replace("?", "{}").format(*params))
    # DuckDB 2.0 : fetchall() pour consommer tout le résultat (cf. count_marches).
    rows = get_cursor().execute(sql, list(params)).fetchall()
    return int(rows[0][0]) if rows else 0


def aggregate_marches(
    jeu: "JeuDeDonnees",
    select_sql: str,
    where_sql: str = "TRUE",
    params: tuple | list = (),
    group_by: str | None = None,
    having: str | None = None,
    order_by: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> pl.DataFrame:
    """SELECT agrégé paramétré contre la table du jeu.

    `select_sql`, `group_by`, `having` et `order_by` sont des fragments SQL
    construits depuis des noms de colonnes validés (jamais de valeur
    utilisateur libre). Les valeurs de filtre passent par le binding `?` via
    `params`. `having` est un fragment SQL construit depuis des noms de
    colonnes validés ; ses valeurs sont liées via `params`, à la suite de
    celles du `WHERE`.
    """
    sql = f"SELECT {select_sql} FROM {jeu.table} WHERE {where_sql}"
    if group_by:
        sql += f" GROUP BY {group_by}"
    if having:
        sql += f" HAVING {having}"
    if order_by:
        sql += f" ORDER BY {order_by}"
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    if offset is not None:
        sql += f" OFFSET {int(offset)}"

    logger.debug("aggregate_marches: " + sql.replace("?", "{}").format(*params))

    # DuckDB 2.0 : .pl() n'existe plus sur execute() -> API relation (sql).
    return get_cursor().sql(sql, params=list(params)).pl()


def count_aggregate(
    jeu: "JeuDeDonnees",
    select_sql: str,
    where_sql: str = "TRUE",
    params: tuple | list = (),
    group_by: str | None = None,
    having: str | None = None,
) -> int:
    """Nombre de lignes renvoyées par un SELECT agrégé (COUNT des groupes).

    Pendant de `count_marches` pour les grilles paginées sur un agrégat : la
    grille a besoin du nombre total de groupes pour dimensionner sa
    pagination, sans rapatrier les groupes eux-mêmes.
    """
    inner = f"SELECT {select_sql} FROM {jeu.table} WHERE {where_sql}"
    if group_by:
        inner += f" GROUP BY {group_by}"
    if having:
        inner += f" HAVING {having}"

    # DuckDB 2.0 : fetchall() pour consommer tout le résultat (cf. count_marches).
    rows = (
        get_cursor().execute(f"SELECT COUNT(*) FROM ({inner})", list(params)).fetchall()
    )
    return int(rows[0][0]) if rows else 0
