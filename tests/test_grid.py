import polars as pl
import pytest

import src.app  # noqa: F401  # instancie l'app → register_page() des pages
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS
from src.pages.tableau import reset_view
from src.utils import grid as grid_module
from src.utils.grid import (
    _cached_count,
    apply_persisted_layout,
    export_dataframe,
    fetch_grid_counts,
    fetch_grid_page,
    fetch_grid_rows,
    grid_column_defs,
)
from src.utils.table import postprocess_page


@pytest.fixture(scope="module")
def flask_app():
    """Minimal Flask app with SimpleCache so @cache.memoize() works in tests
    (même pattern que tests/test_table.py)."""
    from flask import Flask

    from src.utils.cache import cache

    app = Flask(__name__)
    cache.init_app(app, config={"CACHE_TYPE": "SimpleCache"})
    return app


@pytest.fixture(autouse=True)
def reset_cache(flask_app):
    from src.utils.cache import cache

    with flask_app.app_context():
        try:
            cache.clear()
        except (RuntimeError, AttributeError):
            pass
        yield


def test_column_defs_have_field_and_filter():
    defs = grid_column_defs(ATTRIBUTIONS, hidden_columns=[])
    by_field = {d["field"]: d for d in defs}
    assert "objet" in by_field
    # filtre texte par défaut
    assert by_field["objet"]["filter"] == "agTextColumnFilter"
    # montant est numérique
    assert by_field["montant"]["filter"] == "agNumberColumnFilter"
    # headerTooltip présent (définition de colonne)
    assert "headerTooltip" in by_field["objet"]


def test_column_defs_hidden_flag():
    defs = grid_column_defs(ATTRIBUTIONS, hidden_columns=["objet"])
    by_field = {d["field"]: d for d in defs}
    assert by_field["objet"]["hide"] is True


def test_fetch_grid_page_returns_rows_and_count():
    rows, total, total_unique = fetch_grid_page(
        ATTRIBUTIONS, None, None, 0, 20, operateurs=False
    )
    assert isinstance(rows, list)
    assert isinstance(total, int)
    assert total >= len(rows)
    assert total_unique <= total

    if rows:
        # postprocess_page ajoute une colonne 'marche' avec un lien
        assert "marche" in rows[0]


def test_fetch_grid_rows_returns_only_rows():
    # La page est renvoyée seule (sans count) : le count est différé dans
    # fetch_grid_counts, appliqué ensuite côté client via setRowCount.
    rows = fetch_grid_rows(ATTRIBUTIONS, None, None, 0, 20, operateurs=False)
    assert isinstance(rows, list)
    assert rows and "marche" in rows[0]


def test_fetch_grid_counts_returns_totals():
    total, total_unique = fetch_grid_counts(ATTRIBUTIONS, None, operateurs=False)
    assert isinstance(total, int) and total >= 1
    assert 0 < total_unique <= total
    fm = {"objet": {"filterType": "text", "type": "contains", "filter": "zzzzzznope"}}
    assert fetch_grid_counts(ATTRIBUTIONS, fm, operateurs=False) == (0, 0)


def test_fetch_grid_page_filter_reduces_count():
    _, total_all, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 1, operateurs=False)
    fm = {"objet": {"filterType": "text", "type": "contains", "filter": "zzzzzznope"}}
    rows, total_filtered, _ = fetch_grid_page(
        ATTRIBUTIONS, fm, None, 0, 20, operateurs=False
    )
    assert total_filtered <= total_all
    assert rows == [] and total_filtered == 0


def test_fetch_grid_page_offset_slicing():
    rows, _, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 5, operateurs=False)
    assert len(rows) <= 5


def test_export_dataframe_excludes_hidden_columns():
    df = export_dataframe(
        ATTRIBUTIONS, None, None, hidden_columns=["objet"], operateurs=False
    )
    assert "objet" not in df.columns


def test_export_dataframe_sans_colonne_technique():
    df = export_dataframe(ATTRIBUTIONS, None, None, hidden_columns=[], operateurs=False)
    assert "objet_normalise" not in df.columns


def test_export_dataframe_applies_filter():
    fm = {"objet": {"filterType": "text", "type": "contains", "filter": "zzzzzznope"}}
    df = export_dataframe(ATTRIBUTIONS, fm, None, hidden_columns=[], operateurs=False)
    assert df.height == 0


def test_export_dataframe_applies_base_scope():
    """base_where_sql restreint l'export à un sous-ensemble (ex. un acheteur),
    en plus du filterModel — utilisé par acheteur.py/titulaire.py (#41)."""
    # Récupère un acheteur_id présent dans le jeu de test.
    unscoped = export_dataframe(
        ATTRIBUTIONS, None, None, hidden_columns=[], operateurs=False
    )
    assert unscoped.height > 0
    an_acheteur = unscoped["acheteur_id"][0]

    scoped = export_dataframe(
        ATTRIBUTIONS,
        None,
        None,
        hidden_columns=[],
        base_where_sql="acheteur_id = ?",
        base_params=(an_acheteur,),
        operateurs=False,
    )
    assert scoped.height > 0
    assert scoped.height <= unscoped.height
    assert set(scoped["acheteur_id"].to_list()) == {an_acheteur}


def test_fetch_grid_page_caches_count_across_scroll_blocks(flask_app, monkeypatch):
    """Régression revue finale #41 : count_marches ne doit être appelé qu'une
    fois pour des blocs de défilement successifs partageant le même
    where_sql/params (même filtre, start_row différent)."""
    call_count = {"n": 0}
    real_count_marches = grid_module.count_marches

    def counting_count_marches(jeu, where_sql, params):
        call_count["n"] += 1
        return real_count_marches(jeu, where_sql, params)

    monkeypatch.setattr(grid_module, "count_marches", counting_count_marches)

    fm = {"objet": {"filterType": "text", "type": "contains", "filter": "route"}}
    with flask_app.app_context():
        _, total1, _ = fetch_grid_page(ATTRIBUTIONS, fm, None, 0, 20, operateurs=False)
        _, total2, _ = fetch_grid_page(ATTRIBUTIONS, fm, None, 20, 40, operateurs=False)
        _, total3, _ = fetch_grid_page(ATTRIBUTIONS, fm, None, 40, 60, operateurs=False)

    assert call_count["n"] == 1
    assert total1 == total2 == total3


def test_reset_view_clears_filter_and_sort():
    """Régression : le bouton Réinitialiser ('Supprime tous les filtres et les
    tris') ne remettait à zéro que filterModel, jamais le tri (#41)."""
    column_state = [{"colId": "objet", "sort": "asc", "sortIndex": 0, "width": 200}]
    filter_model, new_column_state = reset_view(1, column_state)
    assert filter_model == {}
    assert new_column_state == [
        {"colId": "objet", "sort": None, "sortIndex": None, "width": 200}
    ]


def test_reset_view_preserves_column_width():
    """Le bouton Réinitialiser ne doit remettre à zéro que les filtres et les
    tris, pas la largeur (ni le pinning/ordre) des colonnes."""
    column_state = [
        {"colId": "objet", "sort": "asc", "sortIndex": 0, "width": 350, "hide": True},
        {
            "colId": "montant",
            "sort": None,
            "sortIndex": None,
            "width": 120,
            "hide": False,
        },
    ]
    _, new_column_state = reset_view(1, column_state)
    assert [c["width"] for c in new_column_state] == [350, 120]
    assert [c["hide"] for c in new_column_state] == [True, False]
    assert all(c["sort"] is None and c["sortIndex"] is None for c in new_column_state)


def test_apply_persisted_layout_restores_width_and_order():
    """Régression : la largeur et l'ordre des colonnes choisis par
    l'utilisateur étaient perdus au rechargement de la page, écrasés par les
    columnDefs régénérés par apply_hidden_columns à chaque chargement (#47)."""
    defs = [
        {"field": "marche", "width": 60},
        {"field": "objet", "minWidth": 360},
        {"field": "montant", "width": 150},
        {"field": "acheteur_nom", "width": 200},
    ]
    # L'utilisateur a redimensionné "montant" et déplacé "acheteur_nom" avant "objet"
    column_state = [
        {"colId": "marche", "width": 60},
        {"colId": "acheteur_nom", "width": 200},
        {"colId": "objet", "width": 500},
        {"colId": "montant", "width": 320},
    ]
    result = apply_persisted_layout(defs, column_state)
    assert [d["field"] for d in result] == [
        "marche",
        "acheteur_nom",
        "objet",
        "montant",
    ]
    assert next(d for d in result if d["field"] == "montant")["width"] == 320
    # "objet" n'a pas de clé "width" dans columnDefs (minWidth seulement, cf.
    # grid_column_defs) : columnState en fournit une, elle doit être reprise.
    assert next(d for d in result if d["field"] == "objet")["width"] == 500


def test_apply_persisted_layout_places_unknown_columns_last():
    """Une colonne absente du columnState persisté (jamais vue par
    l'utilisateur, ex. ajout au schéma) doit rester à la fin plutôt que de
    faire planter le tri."""
    defs = [
        {"field": "marche", "width": 60},
        {"field": "objet", "minWidth": 360},
        {"field": "nouvelle_colonne", "width": 130},
    ]
    column_state = [
        {"colId": "objet", "width": 400},
        {"colId": "marche", "width": 60},
    ]
    result = apply_persisted_layout(defs, column_state)
    assert [d["field"] for d in result] == ["objet", "marche", "nouvelle_colonne"]


def test_apply_persisted_layout_noop_without_prior_state():
    """Premier chargement (jamais de columnState persisté) : columnDefs
    inchangés, pas d'erreur sur None/[]."""
    defs = [{"field": "marche", "width": 60}, {"field": "objet", "minWidth": 360}]
    assert apply_persisted_layout(defs, None) == defs
    assert apply_persisted_layout(defs, []) == defs


def test_fetch_grid_page_par_jeu():
    rows, total, unique = fetch_grid_page(
        APPELS_DOFFRES,
        {"acheteur_id": {"filterType": "text", "type": "equals", "filter": "123"}},
        None,
        0,
        100,
        operateurs=False,
    )
    assert (total, unique) == (2, 1)
    _, total_a, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 100, operateurs=False)
    assert total_a == 1


def test_cache_compte_distinct_par_table():
    assert _cached_count("attributions", "TRUE", ()) == 1
    assert _cached_count("appels_doffres", "TRUE", ()) == 4


def test_tri_sur_colonne_absente_ignore():
    rows, _, _ = fetch_grid_page(
        APPELS_DOFFRES,
        None,
        [{"colId": "montant", "sort": "asc"}],
        0,
        10,
        operateurs=False,
    )
    assert len(rows) == 4


def test_loupe_ao_et_urlavis_hors_grille():
    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, None, 0, 10, operateurs=False)
    lot = next(r for r in rows if "24-1" in r["urlAvis"])
    assert 'target="_blank"' in lot["marche"]
    assert 'href="https://www.boamp.fr' in lot["marche"]
    assert "urlAvis" not in {d.get("field") for d in grid_column_defs(APPELS_DOFFRES)}
    assert (
        "urlAvis"
        in export_dataframe(
            APPELS_DOFFRES, None, None, ["objet"], operateurs=False
        ).columns
    )


def test_loupe_ao_vide_sans_urlavis():
    df = pl.DataFrame(
        {
            "uid": ["x"],
            "urlAvis": [None],
            "sourceFile": ["f"],
            "sourceDataset": ["boamp"],
        }
    )
    assert "None" not in postprocess_page(APPELS_DOFFRES, df)["marche"][0]
