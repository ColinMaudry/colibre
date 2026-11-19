"""Logique de grille AG Grid scopée à une entité (acheteur/titulaire).

Factorise ce qui est commun aux pages acheteur.py et titulaire.py :
- scope SQL (WHERE acheteur_id/titulaire_id + année),
- datasource server-side (réutilise fetch_grid_page du Lot 1),
- export Excel filtré (réutilise export_dataframe),
- columnDefs + réapplication de la disposition persistée,
- fabrique de grille à id pattern-matching (persistance filterModel par fiche).

Les callbacks Dash sont enregistrés par register_entity_grid_callbacks()
(cf. module séparé de wiring) ; ici, seules des fonctions pures testables.
"""

from dash import (
    ALL,
    MATCH,
    Input,
    Output,
    State,
    callback,
    ctx,
    dcc,
    no_update,
    set_props,
)

from src.datasets import JeuDeDonnees, compteur
from src.figures import (
    AG_GRID_LOCALE_FR,  # noqa: F401  (réexport pratique)
    ag_grid,
)
from src.pages._compte_shell import current_user_has_subscription
from src.utils.filter_pills import JeuDepuis, register_filter_pills_callbacks
from src.utils.grid import (
    apply_persisted_layout,
    export_dataframe,
    fetch_grid_page,
    grid_column_defs,
)

_TOUTES = "Toutes les années"


def grid_type(org_type: str) -> str:
    """Valeur de la clé `type` de l'id pattern-matching de la grille."""
    return f"{org_type}-grid"


def entity_scope(
    jeu: JeuDeDonnees, org_type: str, entity_id: str, year
) -> tuple[str, list]:
    """WHERE SQL + params liés scopant les requêtes à cette entité (+ année,
    sur `jeu.colonne_date`).

    Reproduit _acheteur_scope/_titulaire_scope des pages, unifié par org_type.
    """
    if org_type == "titulaire":
        where_sql = "titulaire_id = ? AND titulaire_typeIdentifiant = 'SIRET'"
    else:
        where_sql = "acheteur_id = ?"
    params: list = [entity_id]
    if year and year != _TOUTES:
        where_sql += f' AND YEAR("{jeu.colonne_date}") = ?'
        params.append(int(year))
    return where_sql, params


def _sort_model_from_column_state(column_state) -> list:
    """Extrait le sortModel AG Grid d'un columnState (comme tableau.download_data)."""
    return [
        {"colId": c["colId"], "sort": c["sort"]}
        for c in (column_state or [])
        if c.get("sort")
    ]


def entity_grid_column_defs(
    jeu: JeuDeDonnees, hidden_columns, column_state
) -> list[dict]:
    """columnDefs du schéma du jeu + disposition (largeur/ordre) persistée."""
    defs = grid_column_defs(jeu, hidden_columns)
    return apply_persisted_layout(defs, column_state)


def fetch_entity_page(
    jeu: JeuDeDonnees, org_type, entity_id, year, request, *, operateurs: bool
) -> tuple:
    """Datasource server-side scopé pour la grille entité.

    Renvoie ({"rowData": ..., "rowCount": total}, total, total_unique).
    """
    if request is None:
        return no_update, no_update, no_update
    base_where_sql, base_params = entity_scope(jeu, org_type, entity_id, year)
    rows, total, total_unique = fetch_grid_page(
        jeu,
        request.get("filterModel") or None,
        request.get("sortModel") or None,
        request.get("startRow", 0),
        request.get("endRow", 100),
        base_where_sql=base_where_sql,
        base_params=tuple(base_params),
        operateurs=operateurs,
    )
    return {"rowData": rows, "rowCount": total}, total, total_unique


def export_entity_dataframe(
    jeu: JeuDeDonnees,
    org_type,
    entity_id,
    year,
    filter_model,
    column_state,
    *,
    operateurs: bool,
):
    """DataFrame filtré/trié (état courant de la grille) pour l'export Excel."""
    base_where_sql, base_params = entity_scope(jeu, org_type, entity_id, year)
    sort_model = _sort_model_from_column_state(column_state)
    hidden_columns = [c["colId"] for c in (column_state or []) if c.get("hide")]
    return export_dataframe(
        jeu,
        filter_model,
        sort_model,
        hidden_columns,
        base_where_sql=base_where_sql,
        base_params=tuple(base_params),
        operateurs=operateurs,
    )


def clear_sort(column_state) -> list[dict]:
    """columnState avec le tri effacé (sort/sortIndex à None), largeur/ordre/
    épinglage préservés. Approche #47-safe de tableau.reset_view."""
    return [{**col, "sort": None, "sortIndex": None} for col in (column_state or [])]


def build_entity_grid(
    jeu: JeuDeDonnees,
    org_type,
    entity_id,
    year,
    hidden_columns,
    column_state,
    *,
    menu: bool,
):
    """Grille AG Grid à id pattern-matching, scopée à (entité, année).

    L'id inclut entity_id + year → une entrée localStorage de filterModel par
    fiche/année (persistance native scopée) ; avec `menu` (fiche à menu
    « Attributions / Appels d'offres »), il inclut aussi la clé du jeu → un
    filtre par jeu. columnState n'est PAS persisté nativement (géré par un
    store global partagé) : persisted_props=["filterModel"].
    """
    grid_id = {
        "type": grid_type(org_type),
        "entity_id": entity_id,
        "year": year or _TOUTES,
    }
    if menu:
        grid_id["donnees"] = jeu.cle
    defs = entity_grid_column_defs(jeu, hidden_columns, column_state)
    return ag_grid(
        grid_id,
        defs,
        persisted_props=["filterModel"],
        event_listeners={
            "filterChanged": [f"suivreFiltres(params, '{org_type.title()}')"]
        },
    )


def register_entity_grid_callbacks(
    org_type: str, *, jeu_fixe: JeuDeDonnees | None
) -> None:
    """Enregistre les callbacks de grille pour la page org_type (acheteur/titulaire).

    `jeu_fixe` : jeu unique de la page (titulaire), ou None quand la page a un
    menu `{org_type}-donnees` (clé du jeu) : la grille suit alors ce menu, son
    id porte la clé `donnees` et le store `{org_type}-hidden-columns` est
    indexé par jeu (hidden_columns_du_jeu). Avec un jeu fixe, ce store reste
    une liste.

    `entity-grid-columns-state` (columnState) est commun aux deux fiches
    (même clé localStorage) : il est toujours lu et écrit par jeu, avec les
    mêmes helpers, qui lisent l'ancien format liste comme les attributions.
    Ainsi la fiche titulaire, en écrivant l'état des attributions, conserve
    celui des appels d'offres écrit par la fiche acheteur.

    Appelée une fois par page. Utilise des closures sur org_type ; toute la
    logique délègue aux fonctions pures ci-dessus (testées en Task 4).
    """
    from src.datasets import jeu_depuis_cle
    from src.utils.table import hidden_columns_du_jeu, store_avec_hidden_columns

    gtype = grid_type(org_type)
    menu = jeu_fixe is None
    menu_id = f"{org_type}-donnees"
    # Motifs de l'id de la grille (clé `donnees` seulement avec le menu).
    cles = ("entity_id", "year", "donnees") if menu else ("entity_id", "year")
    grille_match = {"type": gtype, **dict.fromkeys(cles, MATCH)}
    grille_all = {"type": gtype, **dict.fromkeys(cles, ALL)}
    entree_menu = [Input(menu_id, "value")] if menu else []
    etat_menu = [State(menu_id, "value")] if menu else []

    def _jeu(cle: tuple) -> JeuDeDonnees:
        """Jeu de la page ; `cle` : valeurs du menu (vide sans menu)."""
        return jeu_depuis_cle(cle[0]) if menu else jeu_fixe

    def _hidden(store, jeu: JeuDeDonnees):
        from src.utils.table import get_default_hidden_columns

        hidden = hidden_columns_du_jeu(store, jeu.cle) if menu else store
        if hidden is None:
            hidden = get_default_hidden_columns(jeu, org_type)
        return hidden

    # 1) Datasource server-side. Une seule sortie MATCH (getRowsResponse de la
    #    grille pattern-matching) : Dash INTERDIT de mélanger une sortie MATCH
    #    avec des sorties fixes (« MATCH wildcards must be on the same keys for
    #    all Outputs », erreur du dev-renderer en mode debug). Les stores totaux
    #    (id fixes) sont donc alimentés impérativement via dash.set_props.
    @callback(
        Output(grille_match, "getRowsResponse"),
        Input(grille_match, "getRowsRequest"),
        prevent_initial_call=True,
    )
    def _get_rows(request):
        gid = ctx.triggered_id  # {"type", "entity_id", "year"[, "donnees"]}
        if request is None or gid is None:
            return no_update
        response, total, total_unique = fetch_entity_page(
            _jeu((gid.get("donnees"),)),
            org_type,
            gid["entity_id"],
            gid["year"],
            request,
            operateurs=current_user_has_subscription(),
        )
        set_props(f"{org_type}-total", {"data": total})
        set_props(f"{org_type}-total-unique", {"data": total_unique})
        return response

    # 2) (Re)construit la grille au changement de fiche (URL), d'année, de jeu
    #    (menu) ou de colonnes masquées. Le remontage réinitialise le
    #    filterModel (accepté au changement de fiche/année) ; pour les colonnes
    #    masquées voir §3bis.
    @callback(
        Output(f"{org_type}-grid-container", "children"),
        Input(f"{org_type}_url", "pathname"),
        Input(f"{org_type}_year", "value"),
        *entree_menu,
        State(f"{org_type}-hidden-columns", "data"),
        State("entity-grid-columns-state", "data"),
    )
    def _build_grid(pathname, year, *valeurs):
        *cle, hidden_store, columns_store = valeurs
        if menu and not cle[0]:
            # Menu pas encore restauré par la page : rien à afficher.
            return no_update
        jeu = _jeu(cle)
        entity_id = (pathname or "").split("/")[-1]
        return build_entity_grid(
            jeu,
            org_type,
            entity_id,
            year,
            _hidden(hidden_store, jeu),
            hidden_columns_du_jeu(columns_store, jeu.cle),
            menu=menu,
        )

    # 3) Persiste columnState (largeur/ordre/tri/visibilité) dans le store global
    #    partagé, sous le jeu de la grille. Input MATCH (grille) → Output fixe
    #    (store). Autorisé Dash 4.4.
    @callback(
        Output("entity-grid-columns-state", "data", allow_duplicate=True),
        Input(grille_match, "columnState"),
        State("entity-grid-columns-state", "data"),
        prevent_initial_call=True,
    )
    def _persist_column_state(column_state, store):
        if not column_state:
            return no_update
        jeu = _jeu((ctx.triggered_id["donnees"],) if menu else ())
        return store_avec_hidden_columns(store, jeu.cle, column_state)

    # 3bis) Colonnes masquées → columnDefs in-place (préserve le filtre courant,
    #       contrairement au remontage). Input fixe → Output ALL (grille unique).
    @callback(
        Output(grille_all, "columnDefs"),
        Input(f"{org_type}-hidden-columns", "data"),
        State(grille_all, "columnState"),
        State(grille_all, "id"),
        prevent_initial_call=True,
    )
    def _apply_hidden_columns(hidden_store, column_states, ids):
        # ALL → listes (une entrée par grille présente, ici 0 ou 1).
        defs = []
        for cs, gid in zip(column_states or [], ids or []):
            jeu = _jeu((gid.get("donnees"),))
            defs.append(entity_grid_column_defs(jeu, _hidden(hidden_store, jeu), cs))
        return defs

    # 4) Reset : efface filtres ET tris (columnState avec sort=None). Bouton fixe
    #    → grille ALL.
    @callback(
        Output(grille_all, "filterModel"),
        Output(grille_all, "columnState"),
        Input(f"btn-{org_type}-reset", "n_clicks"),
        State(grille_all, "columnState"),
        prevent_initial_call=True,
    )
    def _reset(_n, column_states):
        from src.utils.suivi import emettre

        emettre(org_type.capitalize(), "reinitialisation")
        cleared = [clear_sort(cs) for cs in (column_states or [])]
        return [{} for _ in cleared], cleared

    # 4bis) Pastilles des filtres appliqués (#148) : libellés et opérateurs du
    #       jeu du menu quand la page en a un.
    register_filter_pills_callbacks(
        JeuDepuis(State(menu_id, "value"), jeu_depuis_cle) if menu else jeu_fixe,
        org_type,
        grille_all,
    )

    # 5) Export filtré (état courant de la grille). Bouton fixe → Download fixe,
    #    lit filterModel/columnState de la grille via ALL (state).
    @callback(
        Output(f"{org_type}-download-filtered-data", "data"),
        Input(f"btn-download-filtered-data-{org_type}", "n_clicks"),
        State(f"{org_type}_url", "pathname"),
        State(f"{org_type}_year", "value"),
        State(f"{org_type}_nom", "children"),
        State(grille_all, "filterModel"),
        State(grille_all, "columnState"),
        *etat_menu,
        prevent_initial_call=True,
    )
    def _download_filtered(_n, pathname, year, nom, filter_models, column_states, *cle):
        import datetime as _dt

        from src.utils.frontend import EXCEL_MAX_ROWS
        from src.utils.suivi import emettre
        from src.utils.table import write_csv, write_styled_excel

        jeu = _jeu(cle)
        entity_id = (pathname or "").split("/")[-1]
        filter_model = (filter_models or [None])[0]
        column_state = (column_states or [None])[0]
        df = export_entity_dataframe(
            jeu,
            org_type,
            entity_id,
            year,
            filter_model,
            column_state,
            operateurs=current_user_has_subscription(),
        )

        if df.height > EXCEL_MAX_ROWS:
            extension = "csv"

            def to_bytes(buffer):
                write_csv(df, buffer)
        else:
            extension = "xlsx"

            def to_bytes(buffer):
                write_styled_excel(df, buffer)

        emettre(org_type.capitalize(), "telechargement_filtre", extension, df.height)
        date = _dt.datetime.now().strftime("%Y-%m-%d_%H:%M:%S")
        label = nom if isinstance(nom, str) else org_type
        return dcc.send_bytes(
            to_bytes,
            filename=f"{jeu.prefixe_fichier}_filtrées_{label}_{date}.{extension}",
        )

    # 6) Meta : "X marchés (Y lignes)" (cf. `compteur`) + état du bouton d'export filtré
    #    (texte/infobulle Excel ↔ CSV selon get_button_properties).
    @callback(
        Output(f"{org_type}_nb_rows", "children"),
        Output(f"btn-download-filtered-data-{org_type}", "disabled"),
        Output(f"btn-download-filtered-data-{org_type}", "children"),
        Output(f"btn-download-filtered-data-{org_type}", "title"),
        Input(f"{org_type}-total", "data"),
        Input(f"{org_type}-total-unique", "data"),
        *etat_menu,
    )
    def _meta(total, total_unique, *cle):
        from src.utils.frontend import get_button_properties

        total = total or 0
        total_unique = total_unique or 0
        nb_rows = compteur(_jeu(cle), total_unique, total)
        disabled, children, title, download_format = get_button_properties(total)
        return nb_rows, disabled, children, title
