"""Récupération des TableSchema publiés des jeux de données (DECP, AO).

Schéma distant, avec repli sur un cache local écrit à chaque récupération
réussie. Les noms des variables d'environnement (chemin distant, cache) sont
passés en paramètres : un appel par jeu, cf. `src.datasets`.
"""

import json
import os
from collections import OrderedDict

import httpx
from httpx import get

from src.utils import logger


def _validate_schema(raw) -> dict | None:
    if (
        isinstance(raw, dict)
        and isinstance(raw.get("fields"), list)
        and raw["fields"]
        and all(isinstance(c, dict) and "name" in c for c in raw["fields"])
    ):
        return raw
    return None


def _fetch_remote_schema(url: str | None) -> dict | None:
    if not url:
        return None
    try:
        raw = get(url, follow_redirects=True).raise_for_status().json()
    except (
        httpx.HTTPError,
        httpx.TransportError,
        httpx.TimeoutException,
        json.JSONDecodeError,
    ) as e:
        logger.error(f"Schéma distant indisponible ({url}) : {e!r}")
        return None
    return _validate_schema(raw)


def _load_schema_file(path: str) -> dict | None:
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.error(f"Schéma local illisible ({path}) : {e!r}")
        return None
    return _validate_schema(raw)


def _persist_schema_cache(raw: dict, path: str) -> None:
    if not path:
        return
    try:
        tmp = f"{path}.tmp"
        with open(tmp, "w") as f:
            json.dump(raw, f)
        os.replace(tmp, path)
    except (OSError, ValueError) as e:
        logger.warning(f"Écriture du cache schéma échouée ({path}) : {e!r}")


def get_data_schema(path_env: str, cache_env: str, cache_defaut: str) -> OrderedDict:
    """TableSchema indexé par nom de champ.

    `path_env` : variable de l'URL (ou du chemin) du schéma distant ;
    `cache_env` : variable du chemin du cache local, `cache_defaut` à défaut.
    """
    cache_path = os.getenv(cache_env, cache_defaut)
    raw = _fetch_remote_schema(os.getenv(path_env))
    if raw is not None:
        _persist_schema_cache(raw, cache_path)
    else:
        raw = _load_schema_file(cache_path)
    if raw is None:
        raise RuntimeError("Aucun schéma disponible (ni distant ni cache).")
    schema = OrderedDict((c["name"], c) for c in raw["fields"])
    for col in schema.keys():
        new_obj = schema[col]
        if "enum" in new_obj:
            enums = ", ".join(new_obj["enum"])
            new_obj["description"] = (
                f"{new_obj['description']} Valeurs possibles : {enums}"
            )
    return schema
