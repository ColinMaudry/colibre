"""Registre des jeux de données affichés : attributions (DECP) et appels
d'offres (BOAMP/JOUE).

Chaque fonction de requête, de grille, d'export ou de vue reçoit le jeu en
paramètre obligatoire : la table interrogée, le schéma, les libellés et les
réglages d'affichage en dépendent.
"""

import os
from collections import OrderedDict
from dataclasses import dataclass

import polars as pl

from src.db import conn, load_schema
from src.utils.data_schema import get_data_schema


@dataclass(frozen=True)
class JeuDeDonnees:
    cle: str  # valeur du paramètre d'URL
    libelle: str
    table: str
    schema: pl.Schema  # colonnes visibles, lues dans la table
    data_schema: OrderedDict  # TableSchema + colonne virtuelle "marche"
    colonne_date: str
    tri_defaut: str  # ORDER BY par défaut
    colonnes_visibles: tuple[str, ...]
    sql_compte_unique: str
    # ((singulier, pluriel) de l'unité comptée, (singulier, pluriel) des lignes)
    unites: tuple[tuple[str, str], tuple[str, str]]
    url_csv_complet: str
    table_vues: str
    prefixe_fichier: str
    colonnes_hors_grille: tuple[str, ...]
    persistence: bool | str  # `persistence` de la grille du tableau


# Colonnes AO visibles par défaut si DISPLAYED_COLUMNS_AO est absente.
_COLONNES_VISIBLES_AO = (
    "objet, lotIntitule, acheteur_nom, statut, dateLimiteReponse, "
    "datePublicationInitiale, type, procedure, montantEstime, "
    "acheteur_departement_code, sourceDataset"
)


def _colonnes(valeur: str) -> tuple[str, ...]:
    return tuple(c.strip() for c in valeur.split(",") if c.strip())


def _data_schema(
    path_env: str, cache_env: str, cache_defaut: str, titre: str, description: str
) -> OrderedDict:
    data_schema = get_data_schema(path_env, cache_env, cache_defaut)
    # Colonne virtuelle : la loupe, créée à l'affichage par postprocess_page().
    data_schema["marche"] = {
        "name": "marche",
        "type": "string",
        "title": titre,
        "description": description,
    }
    return data_schema


ATTRIBUTIONS = JeuDeDonnees(
    cle="attributions",
    libelle="Attributions",
    table="attributions",
    schema=load_schema(conn, "attributions"),
    data_schema=_data_schema(
        "DATA_SCHEMA_PATH",
        "DATA_SCHEMA_CACHE",
        "./schema.cache.json",
        "Marché",
        "Lien vers la fiche détaillée du marché.",
    ),
    colonne_date="dateNotification",
    tri_defaut='"dateNotification" DESC, uid DESC',
    colonnes_visibles=_colonnes(os.getenv("DISPLAYED_COLUMNS", "")),
    sql_compte_unique="COUNT(DISTINCT uid)",
    unites=(("marché", "marchés"), ("ligne", "lignes")),
    # L'URL de l'API data.gouv.fr redirige toujours vers la dernière version
    # publiée du CSV complet des DECP (mise à jour quotidienne) : pas besoin
    # de générer nous-mêmes un export de 3,19 millions de lignes quand le
    # tableau n'a aucun filtre (#142).
    url_csv_complet=(
        "https://www.data.gouv.fr/api/1/datasets/r/22847056-61df-452d-837d-8b8ceadbfc52"
    ),
    table_vues="tableau",
    prefixe_fichier="decp",
    colonnes_hors_grille=(),
    persistence=True,
)

APPELS_DOFFRES = JeuDeDonnees(
    cle="appels-doffres",
    libelle="Appels d'offres",
    table="appels_doffres",
    schema=load_schema(conn, "appels_doffres"),
    data_schema=_data_schema(
        "DATA_AO_SCHEMA_PATH",
        "DATA_AO_SCHEMA_CACHE",
        "./schema_ao.cache.json",
        "Avis",
        "Lien vers l'avis officiel (BOAMP ou JOUE).",
    ),
    colonne_date="datePublicationInitiale",
    tri_defaut='"datePublicationInitiale" DESC, uid DESC',
    colonnes_visibles=_colonnes(
        os.getenv("DISPLAYED_COLUMNS_AO", _COLONNES_VISIBLES_AO)
    ),
    sql_compte_unique='COUNT(DISTINCT ("sourceDataset", id))',
    unites=(("appel d'offres", "appels d'offres"), ("ligne et lot", "lignes et lots")),
    url_csv_complet=(
        "https://www.data.gouv.fr/api/1/datasets/r/df846468-6748-46cd-a6ff-d84a065efa10"
    ),
    table_vues="tableau-appels-doffres",
    prefixe_fichier="appels-doffres",
    colonnes_hors_grille=("urlAvis",),
    persistence="appels-doffres",
)

JEUX: dict[str, JeuDeDonnees] = {jeu.cle: jeu for jeu in (ATTRIBUTIONS, APPELS_DOFFRES)}


def jeu_depuis_cle(valeur: str | None) -> JeuDeDonnees:
    """Jeu désigné par le paramètre d'URL ; attributions par défaut."""
    return JEUX.get(valeur or "", ATTRIBUTIONS)


def jeu_depuis_table_vues(table_name: str) -> JeuDeDonnees | None:
    """Jeu d'une vue sauvegardée, d'après sa colonne `table_name` ; None si
    aucun jeu ne range ses vues sous ce nom."""
    return next((jeu for jeu in JEUX.values() if jeu.table_vues == table_name), None)


def jeu_depuis_persistence(valeur: bool | str) -> JeuDeDonnees:
    """Jeu affiché par la grille du tableau, d'après sa prop `persistence` ;
    attributions par défaut."""
    return next(
        (jeu for jeu in JEUX.values() if jeu.persistence == valeur), ATTRIBUTIONS
    )


def colonnes_grille(jeu: JeuDeDonnees) -> list[str]:
    """Colonnes de `jeu.schema` affichables dans les grilles, le sélecteur de
    colonnes et les pastilles : sans `jeu.colonnes_hors_grille`."""
    return [c for c in jeu.schema.names() if c not in jeu.colonnes_hors_grille]


def compteur(jeu: JeuDeDonnees, total_unique: int, total: int) -> str:
    """« 3 marchés (4 lignes) » ; singulier pour 0 et 1."""
    from src.utils.table import format_number

    (unite, unites), (ligne, lignes) = jeu.unites
    return (
        f"{format_number(total_unique) or 0} {unite if total_unique <= 1 else unites} "
        f"({format_number(total) or 0} {ligne if total <= 1 else lignes})"
    )
