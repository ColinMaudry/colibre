# Intégration des appels d'offres (#152) : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** rendre les appels d'offres BOAMP/JOUE consultables dans `/tableau` et sur les fiches acheteur, à côté des attributions, avec fusion des acheteurs.

**Architecture :** deux tables DuckDB (`attributions`, `appels_doffres`) construites au démarrage. Un registre `src/datasets.py` décrit chaque jeu (`JeuDeDonnees`), et toute la couche requêtes/grille/export/vues reçoit le jeu en paramètre obligatoire. Sur `/tableau`, l'id de grille reste `tableau_grid` et `persistence` sépare l'état localStorage de chaque jeu.

**Tech Stack :** Python 3.14, Dash 4.4 + dash-ag-grid (modèle infini), DuckDB, Polars, pytest + Selenium (`dash[testing]`).

**Spec :** `docs/superpowers/specs/2026-11-19-appels-doffres-design.md`. La lire en entier avant chaque tâche : les valeurs exactes (libellés, URLs, listes de colonnes) y sont.

## Global Constraints

- Worktree : `/home/colin/git/colibre/.worktrees/issue-152-appels-doffres`, branche `issue-152-appels-doffres`.
- Imports toujours en `src.…` (jamais `utils.…`).
- Aucune valeur par défaut pour le paramètre `jeu` : chaque appelant, dans `src` comme dans `tests`, passe `ATTRIBUTIONS` ou `APPELS_DOFFRES` explicitement. Pas d'alias ni de shim pour les anciens noms (`decp`, `src.db.schema`, `src.utils.data.DATA_SCHEMA`, `table.COLUMNS`, `/marches/<uid>` hors redirection).
- Textes d'interface en français, copiés de la spec.
- Ne pas modifier `CHANGELOG.md`, `src/pages/projet/donnees.py` ni le mode d'emploi de `/tableau`. `CLAUDE.md` est mis à jour (tâches 2 et 3).
- Avant chaque commit : `uv run pre-commit run --files <fichiers>` (ruff), puis le commit.
- Tests unitaires : `uv run pytest <chemin> -q`. Tests Selenium : `uv run pytest <chemin> -q -m selenium` (désélectionnés par défaut).
- Échec préexistant connu, sans rapport : `tests/mcp/test_account_page.py::test_prompt_tips_mentions_columns_and_examples`.

## Review Focus

1. **Anciennes valeurs localStorage** : `tableau-hidden-columns`, `acheteur-hidden-columns` et `entity-grid-columns-state` contiennent aujourd'hui une liste. Elles doivent être lues comme la valeur des attributions, sans erreur ni réinitialisation. Tests : tâches 6 et 8.
2. **`?vue=` d'un jeu combiné à `?donnees=` de l'autre** : on suit la priorité de la spec (`donnees` d'abord). La vue n'est pas appliquée et ses filtres ne fuient pas sur le mauvais schéma. Pas d'exception. Test : tâche 6.
3. **Fiche d'un acheteur présent seulement dans les AO** (`/acheteurs/999`) : la page se rend sans erreur. Stats, carte, histogramme de distance et top titulaires sont vides, la grille s'ouvre en AO. Test : tâche 8.
4. **`urlAvis` nul** (le schéma AO est annoncé instable) : la loupe est vide, jamais un lien `None`. Test : tâche 2.
5. **Tri persisté sur une colonne absente du jeu** (par ex. `montant` en AO, via une vue ou un `sortModel` résiduel) : la colonne est ignorée, pas d'erreur SQL. Test : tâche 2.

---

### Task 1 : Tables `attributions` et `appels_doffres`

**Files :**

- Modify : `src/db.py` (loader, `build_database`, `should_rebuild`, `_ensure_database`, `SCHEMA_VERSION`, `_load_schema`, helpers `FROM decp`)
- Modify : `src/utils/data.py:222` (`FROM decp`), `src/api/routes.py` (`/health` et requêtes : table `attributions`)
- Modify : `.template.env`, `pyproject.toml` (`[tool.pytest.ini_options] env`), `tests/conftest.py`
- Create : `tests/schema_ao.fixture.json`
- Modify (renommage de table dans les fixtures et le SQL des tests) : `tests/conftest.py` (`con_objets`, `con_booleens`), `tests/api/test_filters_objet_normalise.py`, `tests/seo/test_tables_nb_marches.py`, `tests/test_dashboard_filters_to_sql.py`, `tests/test_db.py`, `tests/test_filtre_objet_accents_oe.py`, `tests/test_schema_version.py`, `tests/test_search.py`, `tests/test_text_query.py`, `tests/test_top_org_grid.py`
- Test : `tests/test_db.py`, `tests/test_schema_version.py`

**Interfaces :**

- Produces :
  - les tables `attributions` (ex-`decp`, contenu inchangé) et `appels_doffres`, dans la même base ;
  - `_load_attributions_frame(parquet_path: str) -> pl.DataFrame` (renomme `_load_source_frame`, chemin passé en argument) ;
  - `_load_ao_frame(parquet_path: str) -> pl.DataFrame` ;
  - `should_rebuild(db_path: Path, parquet_paths: list[str]) -> bool` ;
  - `load_schema(c: duckdb.DuckDBPyConnection, table: str) -> pl.Schema` (renomme `_load_schema`, colonnes techniques exclues) ;
  - `SCHEMA_VERSION = 5`.
- Le global `src.db.schema` reste provisoirement (`load_schema(conn, "attributions")`). La tâche 2 le supprime.

Données de test AO (`_TEST_DATA_AO` dans `tests/conftest.py`, écrites dans `tests/test_ao.parquet` comme `_TEST_DATA`). Ce sont 4 lignes ; toute colonne non listée vaut `None` :

| uid               | id         | lotId | acheteur_id | acheteur_nom        | statut   | datePublicationInitiale | dateLimiteReponse (UTC) | techniques                | rectifie | urlAvis                                             |
| ----------------- | ---------- | ----- | ----------- | ------------------- | -------- | ----------------------- | ----------------------- | ------------------------- | -------- | --------------------------------------------------- |
| `boamp_24-1_1`    | `24-1`     | `1`   | `123`       | `ACHETEUR 1`        | `ouvert` | 2026-11-01              | 2026-11-19 23:30        | `["Accord-cadre", "SAD"]` | true     | `https://www.boamp.fr/pages/avis/?q=idweb:"24-1"`   |
| `boamp_24-1_2`    | `24-1`     | `2`   | `123`       | `ACHETEUR 1`        | `clos`   | 2026-11-01              | 2026-11-10 10:00        | `[]`                      | false    | idem                                                |
| `joue_100-2026_0` | `100-2026` | `0`   | `999`       | `None`              | `ouvert` | 2026-10-15              | 2026-12-01 12:00        | `[]`                      | false    | `https://ted.europa.eu/fr/notice/-/detail/100-2026` |
| `boamp_24-3_0`    | `24-3`     | `0`   | `None`      | `Mairie sans SIRET` | `clos`   | 2025-06-01              | `None`                  | `[]`                      | false    | `https://www.boamp.fr/pages/avis/?q=idweb:"24-3"`   |

Colonnes communes à toutes les lignes :

- `objet` : « Objet AO <uid> » ;
- `lotIntitule` : « Lot <lotId> » ;
- `sourceDataset` : préfixe de l'uid ;
- `sourceFile` : `test.xml` ;
- `acheteur_departement_code` / `_nom` / `acheteur_commune_nom` : `75` / `Paris` / `Paris` pour `123`, `35` / `Ille-et-Vilaine` / `Rennes` pour `999`, `None` sinon ;
- `type` : `Services` ;
- `procedure` : `Procédure adaptée` ;
- `montantEstime` : 1000.0 ;
- `codeCPV` : `71600000`.

Types parquet attendus :

- `dateLimiteReponse` : `pl.Datetime("us", "UTC")` ;
- `datePublicationInitiale` : `pl.Date` ;
- `techniques` : `pl.List(pl.String)` ;
- `rectifie` : `pl.Boolean`.

`tests/schema_ao.fixture.json` : TableSchema `{"fields": [...]}` avec un champ (`name`, `type`, `title`, `description`) par colonne de `_TEST_DATA_AO`. `statut` porte `"enum": ["ouvert","clos","annule","pre-information"]`. Titres : ceux du schéma publié (`/tmp/ao.parquet` n'est pas requis ; le schéma est à <https://www.data.gouv.fr/api/1/datasets/r/c02f36c5-2b7c-44c8-8ae1-9a722d91fabc>).

Variables (valeurs : spec §1, Configuration) :

- dans `.template.env` : `DATA_AO_PARQUET_PATH`, `DATA_AO_SCHEMA_PATH`, `DATA_AO_SCHEMA_CACHE`, `DISPLAYED_COLUMNS_AO` ;
- dans `pyproject.toml` : `DATA_AO_PARQUET_PATH=tests/test_ao.parquet` ;
- dans le conftest : copie de `tests/schema_ao.fixture.json` vers `tests/schema_ao.cache.json`, `DATA_AO_SCHEMA_CACHE` pointée dessus, `DATA_AO_SCHEMA_PATH` retirée de l'environnement, `tests/schema_ao.cache.json` et `tests/test_ao.parquet` ajoutés au `.gitignore`.

- [ ] **Step 1 : écrire les tests qui échouent** dans `tests/test_db.py`

```python
def test_load_ao_frame_conversions():
    df = _load_ao_frame("tests/test_ao.parquet")
    lot1 = df.filter(pl.col("uid") == "boamp_24-1_1").row(0, named=True)
    assert lot1["techniques"] == "Accord-cadre, SAD"
    assert lot1["rectifie"] == "oui"
    assert df.schema["dateLimiteReponse"] == pl.Date
    assert lot1["dateLimiteReponse"] == datetime.date(2026, 11, 20)  # 23:30 UTC = 00:30 Paris
    joue = df.filter(pl.col("uid") == "joue_100-2026_0").row(0, named=True)
    assert joue["acheteur_nom"] == "[Inconnu de l'INSEE (999)]"
    sans = df.filter(pl.col("uid") == "boamp_24-3_0").row(0, named=True)
    assert sans["acheteur_nom"] == "Mairie sans SIRET"
    assert df["uid"].to_list()[0] in {"boamp_24-1_1", "boamp_24-1_2"}  # tri datePublicationInitiale DESC

def test_build_database_cree_les_deux_tables(tmp_path):
    build_database(tmp_path / "t.duckdb")
    with duckdb.connect(str(tmp_path / "t.duckdb"), read_only=True) as c:
        tables = {r[0] for r in c.execute("SHOW TABLES").fetchall()}
        assert {"attributions", "appels_doffres"} <= tables and "decp" not in tables
        cols = {r[0] for r in c.execute("DESCRIBE appels_doffres").fetchall()}
        assert {"objet_normalise", "acheteur_nom_normalise"} <= cols
        assert "titulaire_nom_normalise" not in cols
        assert c.execute("SELECT COUNT(*) FROM appels_doffres").fetchone()[0] == 4

def test_should_rebuild_si_parquet_ao_plus_recent(tmp_path, monkeypatch): ...
    # base à jour vis-à-vis du parquet attributions ; get_last_modified monkeypatché
    # pour renvoyer un mtime postérieur à la base pour le seul chemin AO → True
```

Dans `tests/test_schema_version.py`, la valeur attendue passe à 5.

- [ ] **Step 2 : lancer les tests et vérifier qu'ils échouent**

Run : `uv run pytest tests/test_db.py tests/test_schema_version.py -q`
Attendu : FAIL (`_load_ao_frame` n'existe pas, ou `decp` toujours présente).

- [ ] **Step 3 : implémenter dans `src/db.py`**

- `_load_ao_frame` : conversions dans l'ordre de la spec §1. Les booléens sont convertis avec `cs.Boolean` comme aujourd'hui. Les listes passent par `pl.col(cs.by_dtype(pl.List(pl.String))).list.join(", ")`. Pour la date : `pl.col("dateLimiteReponse").dt.convert_time_zone("Europe/Paris").dt.date()`. Le nom inconnu n'est remplacé que si `acheteur_id` n'est pas nul.
- `build_database` :
  - écrit un parquet de staging par table ;
  - crée `attributions`, puis `appels_doffres` ;
  - les colonnes normalisées sont celles de `NORMALIZED_COLUMNS` dont la source existe dans le frame ;
  - les tables SEO (`SQL_ACHETEURS_DEPARTEMENT`, etc.) lisent `attributions`.
- `_ensure_database` passe `[DATA_FILE_PARQUET_PATH, DATA_AO_PARQUET_PATH]` à `should_rebuild`. `should_rebuild` reconstruit si l'un des deux `get_last_modified` dépasse le `mtime` de la base.
- Ajouter la ligne d'historique de `SCHEMA_VERSION` (texte : spec §1).
- Remplacer `FROM decp` par `FROM attributions` partout (`src/db.py`, `src/utils/data.py`, `src/api/routes.py`) et dans les tests listés.

- [ ] **Step 4 : lancer les tests**

Run : `uv run pytest -q`
Attendu : les nouveaux tests passent, rien d'autre ne casse à part l'échec préexistant connu.

- [ ] **Step 5 : commit** « Tables attributions et appels_doffres (#152) »

---

### Task 2 : Registre des jeux et jeu en paramètre obligatoire

**Files :**

- Create : `src/datasets.py`, `src/utils/data_schema.py`
- Modify : `src/db.py` (helpers, suppression du global `schema`), `src/utils/data.py` (récupération du schéma déplacée, `DATA_SCHEMA` supprimé), `src/utils/grid.py`, `src/utils/table.py`, `src/utils/entity_grid.py`, `src/utils/filter_pills.py`, `src/saved_views/resolve.py`, `src/figures.py` (`make_column_picker`, `ag_grid`, `observatoire_cards_columns`, libellés en `DATA_SCHEMA`), `src/utils/frontend.py`, `src/utils/top_org_grid.py`
- Modify (appelants, tous avec `ATTRIBUTIONS`) : `src/api/routes.py`, `src/mcp/queries.py`, `src/pages/acheteur.py`, `src/pages/titulaire.py`, `src/pages/marche.py`, `src/pages/observatoire.py`, `src/pages/recherche.py`, `src/pages/tableau.py`, `src/utils/data.py`
- Modify (tests qui appellent ces API) : `tests/api/test_db_aggregate.py`, `tests/mcp/test_queries.py`, `tests/saved_views/test_resolve.py`, `tests/test_db.py`, `tests/test_entity_grid.py`, `tests/test_entity_grid_datasource.py`, `tests/test_export_format_switch.py`, `tests/test_filter_pills.py`, `tests/test_filtre_booleen_drapeau.py`, `tests/test_grid.py`, `tests/test_observatoire_cards_columns.py`, `tests/test_observatoire_sans_previsualisation.py`, `tests/test_schema.py`, `tests/test_schema_champs.py`, `tests/test_selecteurs_colonnes_sans_echo.py`, `tests/test_suivi_telechargements.py`, `tests/test_table.py`, `tests/test_tableau_colonnes_echo.py`, `tests/test_tableau_download_button.py`, `tests/test_tableau_filtre_organisme.py`, `tests/test_theme_cache.py`, ainsi que tout autre test trouvé par `rg -l 'src.db import .*schema|DATA_SCHEMA|query_marches|fetch_grid_page|grid_column_defs|postprocess_page' tests`
- Modify : `CLAUDE.md` (section Data layer, contenu : spec §9)
- Test : `tests/test_datasets.py` (création), `tests/test_grid.py`, `tests/test_table.py`

**Interfaces :**

- Consumes : tâche 1 (`load_schema`, tables).
- Produces :

```python
# src/utils/data_schema.py — déplacé depuis src/utils/data.py
def get_data_schema(path_env: str, cache_env: str, cache_defaut: str) -> OrderedDict

# src/datasets.py
@dataclass(frozen=True)
class JeuDeDonnees: ...   # champs exacts : spec §2
ATTRIBUTIONS: JeuDeDonnees
APPELS_DOFFRES: JeuDeDonnees
JEUX: dict[str, JeuDeDonnees]          # clé = jeu.cle
def jeu_depuis_cle(valeur: str | None) -> JeuDeDonnees
def compteur(jeu: JeuDeDonnees, total_unique: int, total: int) -> str
    # "1 appel d'offres (2 lignes et lots)", "3 marchés (4 lignes)" ; singulier pour 0 et 1

# src/db.py — jeu en premier paramètre positionnel, reste de la signature inchangé
query_marches(jeu, where_sql="TRUE", params=(), columns=None, order_by=None, limit=None, offset=None)
count_marches(jeu, where_sql="TRUE", params=())
count_unique_marches(jeu, where_sql="TRUE", params=())   # utilise jeu.sql_compte_unique
aggregate_marches(jeu, select_sql, where_sql="TRUE", ...)
count_aggregate(jeu, select_sql, where_sql="TRUE", ...)

# src/utils/grid.py
_cached_count(table: str, where_sql: str, params: tuple) -> int
_cached_unique_count(table: str, where_sql: str, params: tuple) -> int
fetch_grid_page(jeu, filter_model, sort_model, start_row, end_row, base_where_sql="TRUE", base_params=(), *, operateurs)
export_dataframe(jeu, filter_model, sort_model, hidden_columns, base_where_sql="TRUE", base_params=(), *, operateurs)
grid_column_defs(jeu, hidden_columns=None)

# src/utils/table.py
postprocess_page(jeu, dff) ; get_default_hidden_columns(jeu, page)
hidden_columns_from_selection(jeu, selected_rows) ; selection_from_hidden_columns(jeu, hidden_columns)

# autres
figures.make_column_picker(jeu, page) ; figures.ag_grid(..., persistence: bool | str = True)
filter_pills.describe_filter(jeu, col, spec, operateurs)
saved_views.resolve.resolve_vue_param(vue_param, jeu) ; vue_autorise_operateurs(..., jeu)
entity_grid.entity_scope(jeu, org_type, entity_id, year)   # année sur jeu.colonne_date
entity_grid.fetch_entity_page(jeu, ...) ; export_entity_dataframe(jeu, ...) ; build_entity_grid(jeu, ...)
```

Valeurs du registre :

- attributions :
  - `table="attributions"`, `colonne_date="dateNotification"`, `tri_defaut='"dateNotification" DESC, uid DESC'` ;
  - `colonnes_visibles` lues dans `DISPLAYED_COLUMNS` ;
  - `url_csv_complet` = l'actuel `DECP_CSV_COMPLET_URL` (déplacé depuis `tableau.py`) ;
  - `prefixe_fichier="decp"`, `table_vues="tableau"`, `persistence=True`, `colonnes_hors_grille=()`.
- AO :
  - `table="appels_doffres"`, `colonne_date="datePublicationInitiale"`, `tri_defaut='"datePublicationInitiale" DESC, uid DESC'` ;
  - `colonnes_visibles` lues dans `DISPLAYED_COLUMNS_AO`, avec repli sur la liste de la spec si la variable est absente ;
  - `url_csv_complet="https://www.data.gouv.fr/api/1/datasets/r/df846468-6748-46cd-a6ff-d84a065efa10"` ;
  - `prefixe_fichier="appels-doffres"`, `table_vues="tableau-appels-doffres"`, `persistence="appels-doffres"`, `colonnes_hors_grille=("urlAvis",)`.
- Colonne virtuelle `marche` de `data_schema` :
  - attributions : titre « Marché », description inchangée ;
  - AO : titre « Avis », description « Lien vers l'avis officiel (BOAMP ou JOUE). ».

Le schéma des colonnes de grille d'un jeu est `jeu.schema` privé de `jeu.colonnes_hors_grille`. Les fonctions concernées sont `grid_column_defs`, `make_column_picker`, `hidden_columns_from_selection`, `selection_from_hidden_columns` et `get_default_hidden_columns`. `query_marches`, sans `columns`, sélectionne `jeu.schema` complet, `urlAvis` compris. `export_dataframe` ajoute toujours `colonnes_hors_grille` aux colonnes exportées.

`get_default_hidden_columns(jeu, page)` :

- `page="tableau"` : `jeu.colonnes_visibles` ;
- `page="acheteur"` avec les attributions : liste actuelle ;
- `page="acheteur"` avec les AO : `jeu.colonnes_visibles` moins `acheteur_nom` ;
- `page="titulaire"` : liste actuelle.

La loupe, dans `postprocess_page` :

- avec les AO : `<a href="{urlAvis}" target="_blank" rel="noopener" title="Voir l'avis">🔍</a>`, ou une chaîne vide si `urlAvis` est vide ;
- avec les attributions : le lien actuel. La tâche 3 change l'URL.

`format_values` formate `montantEstime` comme `montant`.

- [ ] **Step 1 : écrire les tests qui échouent**

```python
# tests/test_datasets.py
def test_jeu_depuis_cle():
    assert jeu_depuis_cle("appels-doffres") is APPELS_DOFFRES
    assert jeu_depuis_cle(None) is ATTRIBUTIONS and jeu_depuis_cle("xxx") is ATTRIBUTIONS

def test_compteur():
    assert compteur(APPELS_DOFFRES, 1, 2) == "1 appel d'offres (2 lignes et lots)"
    assert compteur(ATTRIBUTIONS, 3, 4) == "3 marchés (4 lignes)"
    assert compteur(ATTRIBUTIONS, 1, 1) == "1 marché (1 ligne)"

# tests/test_grid.py (fixture reset_cache)
def test_fetch_grid_page_par_jeu():
    rows, total, unique = fetch_grid_page(APPELS_DOFFRES, {"acheteur_id": {"filterType": "text", "type": "equals", "filter": "123"}}, None, 0, 100, operateurs=False)
    assert (total, unique) == (2, 1)
    _, total_a, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 100, operateurs=False)
    assert total_a == 1

def test_cache_compte_distinct_par_table():
    assert _cached_count("attributions", "TRUE", ()) == 1
    assert _cached_count("appels_doffres", "TRUE", ()) == 4

def test_tri_sur_colonne_absente_ignore():
    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, [{"colId": "montant", "sort": "asc"}], 0, 10, operateurs=False)
    assert len(rows) == 4

def test_loupe_ao_et_urlavis_hors_grille():
    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, None, 0, 10, operateurs=False)
    lot = next(r for r in rows if "24-1" in r["urlAvis"])
    assert 'target="_blank"' in lot["marche"] and 'href="https://www.boamp.fr' in lot["marche"]
    assert "urlAvis" not in {d.get("field") for d in grid_column_defs(APPELS_DOFFRES)}
    assert "urlAvis" in export_dataframe(APPELS_DOFFRES, None, None, ["objet"], operateurs=False).columns

def test_loupe_ao_vide_sans_urlavis():
    df = pl.DataFrame({"uid": ["x"], "urlAvis": [None], "sourceFile": ["f"], "sourceDataset": ["boamp"]})
    assert "None" not in postprocess_page(APPELS_DOFFRES, df)["marche"][0]
```

- [ ] **Step 2 : lancer les tests et vérifier qu'ils échouent**

Run : `uv run pytest tests/test_datasets.py tests/test_grid.py -q`
Attendu : FAIL (`src.datasets` introuvable).

- [ ] **Step 3 : implémenter le registre et migrer tous les appelants**

Ordre d'import, sans cycle : `src.db` → `src.utils.data_schema` → `src.datasets` → `src.utils.data` (`build_org_frame` utilise `ATTRIBUTIONS`). Les consommateurs de `DATA_SCHEMA` lisent `jeu.data_schema`, et ceux hors périmètre `ATTRIBUTIONS.data_schema`. Les modules `api`, `mcp` et `observatoire` passent `ATTRIBUTIONS` : leur comportement ne change pas. `tableau.py` et `acheteur.py` passent eux aussi `ATTRIBUTIONS` à ce stade. Les compteurs de grille existants (`update_meta` dans `tableau.py`, `_meta` dans `entity_grid.py`) utilisent `compteur(...)`. Remplacer `"1 marchés (1 lignes)"` par `"1 marché (1 ligne)"` dans `tests/saved_views/test_tableau_share.py:264`. Mettre à jour `CLAUDE.md`.

- [ ] **Step 4 : lancer les tests**

Run : `uv run pytest -q`
Attendu : tout passe, à part l'échec préexistant connu.

- [ ] **Step 5 : commit** « Registre des jeux de données, jeu passé aux requêtes et grilles (#152) »

---

### Task 3 : `/marches/<uid>` devient `/attributions/<uid>` (301)

**Files :**

- Modify : `src/pages/marche.py:27,248`, `src/app.py` (route à côté de `_redirect_a_propos`), `src/utils/table.py:106,124,125` et la loupe, `src/seo/routes.py:117`, `src/mcp/queries.py:163`, `src/not_found.py:19`, `CLAUDE.md` (tableau des pages)
- Test : `tests/test_redirection_attributions.py` (création), et les tests existants qui vérifient `/marches/` (`rg -l '/marches/' tests`)

**Interfaces :**

- Consumes : tâche 2 (`postprocess_page(jeu, dff)`).
- Produces : la route Flask `_redirect_marches(uid)`.

- [ ] **Step 1 : écrire les tests qui échouent**

```python
def test_marches_redirige_en_301():
    from src.app import app
    r = app.server.test_client().get("/marches/abc?x=1")
    assert r.status_code == 301 and r.headers["Location"].endswith("/attributions/abc?x=1")

def test_loupe_attributions():
    rows, _, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 10, operateurs=False)
    assert 'href="/attributions/1"' in rows[0]["marche"]
```

- [ ] **Step 2 : lancer les tests et vérifier qu'ils échouent**

Run : `uv run pytest tests/test_redirection_attributions.py -q` → FAIL (404, `/marches/1`).

- [ ] **Step 3 : implémenter**

`redirect(f"/attributions/{uid}" + (f"?{request.query_string.decode()}" if request.query_string else ""), code=301)`. Mettre à jour les liens listés. Les liens absolus de `src/pages/projet/donnees.py` restent inchangés.

- [ ] **Step 4 : lancer les tests**

Run : `uv run pytest -q` → tout passe, y compris les tests `/marches/` mis à jour.

- [ ] **Step 5 : commit** « /marches/<uid> devient /attributions/<uid> avec redirection 301 (#152) »

---

### Task 4 : Fusion des acheteurs et recherche d'accueil

**Files :**

- Modify : `src/utils/data.py` (`build_org_frame`), `src/utils/search.py`, `src/pages/recherche.py` (colonnes et largeurs, `"Marchés": 95` devient `"Attributions"`), et tout consommateur de la colonne `"Marchés"` (`rg -n '"Marchés"' src`)
- Test : `tests/test_search.py`, `tests/test_build_org_frame.py` (création)

**Interfaces :**

- Produces :
  - `DF_ACHETEURS` : une ligne par (`acheteur_id`, colonnes `acheteur_*` communes), plus les colonnes `"Attributions"` (int) et `"Appels d'offres"` (int) ;
  - `DF_TITULAIRES` : colonne `"Attributions"` (ex-`"Marchés"`) ;
  - `search_org` renvoie `{org}_id`, `{org}_nom`, `Département`, `Attributions`, plus `Appels d'offres` pour les acheteurs. Le tri se fait sur `Attributions` décroissant.

Le SQL de `build_org_frame("acheteur")` est imposé par la règle de fusion de la spec §1. En voici la forme attendue :

```sql
WITH a AS (SELECT <cols communes>, COUNT(*) AS n FROM attributions GROUP BY <cols communes>),
     o AS (SELECT acheteur_id, any_value(<chaque col commune>) ..., COUNT(DISTINCT ("sourceDataset", id)) FILTER (WHERE statut = 'ouvert') AS n_ao
           FROM appels_doffres WHERE acheteur_id IS NOT NULL GROUP BY acheteur_id)
SELECT COALESCE(a.acheteur_id, o.acheteur_id) AS acheteur_id, COALESCE(a.<col>, o.<col>) ..., COALESCE(a.n, 0) AS "Attributions", COALESCE(o.n_ao, 0) AS "Appels d'offres"
FROM a FULL OUTER JOIN o USING (acheteur_id)
```

« Colonnes communes » : les colonnes `acheteur_*` présentes dans les deux schémas, hors `acheteur_id`, latitude et longitude.

Dans `recherche.py`, les colonnes `acheteur_id` et `titulaire_id` sont retirées des `columnDefs`, mais restent dans les données (les callbacks les lisent).

- [ ] **Step 1 : écrire les tests qui échouent**

```python
def test_fusion_acheteurs():
    df = build_org_frame("acheteur")
    assert df.filter(pl.col("acheteur_id") == "123").height == 1
    r123 = df.filter(pl.col("acheteur_id") == "123").row(0, named=True)
    assert (r123["Attributions"], r123["Appels d'offres"]) == (1, 1)  # 2 lots, 1 AO ouvert
    r999 = df.filter(pl.col("acheteur_id") == "999").row(0, named=True)
    assert (r999["Attributions"], r999["Appels d'offres"]) == (0, 1)
    assert df.filter(pl.col("acheteur_id").is_null()).height == 0

def test_recherche_triee_par_attributions():
    res = search_org(DF_ACHETEURS, "paris", "acheteur")   # 123 (Paris)
    assert res.columns[-2:] == ["Attributions", "Appels d'offres"]
    res = search_org(DF_ACHETEURS, "acheteur", "acheteur")
    assert res["Attributions"].to_list() == sorted(res["Attributions"].to_list(), reverse=True)
```

Ajouter dans `tests/test_search.py` un test qui vérifie que `recherche.py` n'expose pas de colonne `acheteur_id` ni `titulaire_id` dans ses `columnDefs`.

- [ ] **Step 2 : lancer les tests et vérifier qu'ils échouent** : `uv run pytest tests/test_build_org_frame.py tests/test_search.py -q` → FAIL.
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : lancer les tests** : `uv run pytest -q` → tout passe.
- [ ] **Step 5 : commit** « Fusion des acheteurs des appels d'offres, recherche d'accueil (#152) »

---

### Task 5 : Vues sauvegardées par jeu

**Files :**

- Modify : `src/saved_views/resolve.py` (`resolve_vue_param` renvoie aussi `"donnees"` : la clé du jeu déduite de `table_name`, et utilise le schéma de ce jeu), `src/pages/compte/vues.py:29,80,118` (liste des deux jeux, colonne « Données » dans `views_table`), `src/saved_views/ui.py` (`views_table`, `_view_row`)
- Test : `tests/saved_views/test_resolve.py`, `tests/saved_views/test_db.py` (s'il existe, sinon `test_resolve.py`)

**Interfaces :**

- Consumes : tâche 2.
- Produces :
  - `resolve_vue_param(vue_param: str | None) -> dict`. Le jeu n'est plus un paramètre : il est lu dans la vue. Le dict contient les clés actuelles plus `"donnees": str | None` ;
  - `jeu_depuis_table_vues(table_name: str) -> JeuDeDonnees`, dans `src/datasets.py`.
- Pas de migration SQLite : `table_name` existe déjà, et les vues actuelles valent `"tableau"`, c'est-à-dire les attributions.

- [ ] **Step 1 : écrire les tests qui échouent**

```python
def test_resolve_vue_ao(user_id):
    token = db.upsert(user_id, "tableau-appels-doffres", "AO 123", json.dumps({"ast": ast_to_dict(filtermodel_to_ast({"statut": {"filterType": "text", "type": "equals", "filter": "ouvert"}}, APPELS_DOFFRES.schema)), "columnState": []}))
    res = resolve_vue_param(f"{token}_ao-123")
    assert res["found"] and res["donnees"] == "appels-doffres" and "statut" in res["filter_model"]

def test_list_views_separees(user_id):
    # une vue par table_name → list_views(user_id, "tableau") n'inclut pas la vue AO
```

- [ ] **Step 2 : FAIL.** - [ ] **Step 3 : implémenter.** - [ ] **Step 4 :** `uv run pytest tests/saved_views -q` → PASS. - [ ] **Step 5 : commit** « Vues sauvegardées par jeu de données (#152) »

---

### Task 6 : `/tableau`, menu de jeu et bascule de la grille

**Files :**

- Modify : `src/pages/tableau.py` (layout, `layout(**query)`, callbacks listés plus bas), `src/figures.py` (`ag_grid`), `src/assets/dashAgGridFunctions.js` ou un nouveau `src/assets/donnees.js` (callbacks client), `src/assets/css/` (alignement à droite du menu dans `.table-toolbar`)
- Test : `tests/test_tableau_donnees.py` (création), `tests/test_tableau_donnees_selenium.py` (création)

**Interfaces :**

- Consumes : tâches 2 et 5 (`jeu_depuis_cle`, `resolve_vue_param(...)["donnees"]`).
- Produces :
  - `resoudre_donnees(search: str, valeur_locale: str | None) -> str` dans `tableau.py`, une fonction pure qui renvoie une clé de jeu ;
  - `hidden_columns_du_jeu(store: list | dict | None, cle: str) -> list | None` et `store_avec_hidden_columns(store, cle, hidden) -> dict` dans `src/utils/table.py`, réutilisées par la tâche 8 ;
  - les composants `tableau-donnees` (Dropdown) et `tableau-donnees-persiste` (Store local).

Comportement (spec §3) :

- `resoudre_donnees` suit la priorité `?donnees=` valide > jeu de la vue `?vue=` > valeur locale > `attributions`, et force `attributions` si `?titulaire_id=` est présent.
- Le layout lit `donnees` dans `**query` et construit `DATATABLE` (`ag_grid(..., persistence=jeu.persistence)` et `grid_column_defs(jeu, ...)`) et `make_column_picker(jeu, "tableau")` pour ce jeu. `DATATABLE` n'est donc plus une constante de module.
- Au chargement, un callback (`Input tableau_url.search`, `State tableau-donnees-persiste.data`) écrit `tableau-donnees.value` avec `resoudre_donnees`.
- Un callback de bascule réagit à `Input tableau-donnees.value` et écrit `tableau_grid.persistence`, `tableau_grid.columnDefs`, `tableau_columns_body.children` (sélecteur du jeu) et `tableau-donnees-persiste.data`. Il ne fait rien si `persistence` correspond déjà au jeu.
- Un callback client réagit à `Input tableau_grid.persistence` : `history.replaceState` avec `donnees=<clé>` (les autres paramètres sont conservés), puis `dash_ag_grid.getApiAsync("tableau_grid").then(api => api.purgeInfiniteCache())`.
- `get_rows_tableau` ajoute `State("tableau_grid", "persistence")`. Le jeu est `ATTRIBUTIONS` si la valeur est `True`, `APPELS_DOFFRES` si elle vaut `"appels-doffres"`. Ajouter `jeu_depuis_persistence(valeur) -> JeuDeDonnees` dans `src/datasets.py`.
- `update_hidden_columns_from_checkboxes`, `apply_hidden_columns` et `update_checkboxes_from_hidden_columns` lisent et écrivent `tableau-hidden-columns` par jeu, via les helpers. Une ancienne valeur au format liste est lue comme celle des attributions.
- `store_vue_resolution` / `apply_vue_resolution_cb` : une vue dont le `donnees` diffère du jeu retenu n'est pas appliquée (pas de sortie vers la grille).

- [ ] **Step 1 : écrire les tests unitaires qui échouent**

```python
@pytest.mark.parametrize("search,local,attendu", [
    ("?donnees=appels-doffres", "attributions", "appels-doffres"),
    ("?donnees=n-importe", "appels-doffres", "appels-doffres"),
    ("", None, "attributions"),
    ("?titulaire_id=345&donnees=appels-doffres", "appels-doffres", "attributions"),
    ("?acheteur_id=123&donnees=appels-doffres", None, "appels-doffres"),
])
def test_resoudre_donnees(search, local, attendu): ...

def test_resoudre_donnees_vue_ao(vue_ao_token):   # vue créée en table tableau-appels-doffres
    assert resoudre_donnees(f"?vue={vue_ao_token}", "attributions") == "appels-doffres"

def test_vue_ao_avec_donnees_attributions_non_appliquee(vue_ao_token): ...
    # store_vue_resolution(f"?vue={tok}&donnees=attributions") ne produit aucun filterModel portant sur "statut"

def test_hidden_columns_ancien_format():
    assert hidden_columns_du_jeu(["objet"], "attributions") == ["objet"]
    assert hidden_columns_du_jeu(["objet"], "appels-doffres") is None
    assert store_avec_hidden_columns(["objet"], "appels-doffres", ["statut"]) == {"attributions": ["objet"], "appels-doffres": ["statut"]}

def test_layout_donnees_ao(tableau_mod):
    assert '"appels-doffres"' in str(tableau_mod.layout(donnees="appels-doffres"))
```

- [ ] **Step 2 : FAIL** : `uv run pytest tests/test_tableau_donnees.py -q`.
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : écrire le test Selenium** `test_bascule_conserve_filtre_par_jeu(dash_duo)`, sur le modèle de `tests/test_tableau_ag_grid.py` :
  1. ouvrir `/tableau` et filtrer `objet` = « Objet test » (floating filter + Entrée) ;
  2. choisir « Appels d'offres » et attendre `#nb_rows` contenant « 3 appels d'offres (4 lignes et lots) » (3 couples `sourceDataset`/`id` distincts) ;
  3. filtrer `objet` = « 24-1 » : `#nb_rows` contient « 1 appel d'offres (2 lignes et lots) » ;
  4. vérifier que `driver.current_url` contient `donnees=appels-doffres` ;
  5. revenir sur « Attributions » : le floating filter `objet` vaut « Objet test » ;
  6. recharger `/tableau` sans paramètre : le menu vaut « Attributions », c'est-à-dire la dernière valeur choisie.
- [ ] **Step 5 : lancer les tests** : `uv run pytest tests/test_tableau_donnees.py tests/test_tableau_donnees_selenium.py tests/test_tableau_ag_grid.py tests/test_tableau_column_persist.py -q -m "selenium or not selenium"` → PASS ; puis `uv run pytest -q`.
- [ ] **Step 6 : commit** « /tableau : choix du jeu de données (#152) »

---

### Task 7 : `/tableau`, outils en mode appels d'offres

**Files :**

- Modify : `src/pages/tableau.py` (`update_meta`, `download_data`, `reset_view`, `save_view`, `populate_saved_views_menu`, `populate_overwrite_select`, `apply_saved_view`, pastilles, mode observatoire, texte d'introduction, `dataset_jsonld`), `src/utils/filter_pills.py` (`register_filter_pills_callbacks` : un `State` de jeu), `src/utils/table.py` (`add_links` : lien « filtrer cet acheteur » avec `&donnees=appels-doffres` quand le jeu est AO)
- Test : `tests/test_tableau_outils_ao.py` (création), `tests/test_tableau_mode_observatoire.py`, `tests/test_tableau_download_button.py`

**Interfaces :**

- Consumes : tâche 6 (`tableau-donnees.value`, `jeu_depuis_cle`), tâche 2 (`compteur`).
- Produces : pas de nouvelle API.

Comportement (spec §3, « Outils en mode AO ») :

- `update_meta` affiche `compteur(jeu, …)`. Sans filtre, `href=jeu.url_csv_complet`, avec l'infobulle exacte « Fichier compressé (.gz) : sous Windows, l'ouvrir avec 7-Zip », pour les deux jeux.
- `download_data` utilise `export_dataframe(jeu, …)` et le nom de fichier `f"{jeu.prefixe_fichier}_{date}.{ext}"`.
- Les vues utilisent `jeu.table_vues`.
- Le mode observatoire est désactivé et forcé à `False` en AO, avec l'infobulle « Pas encore disponible pour les appels d'offres ». Le store `tableau-mode-observatoire-persiste` n'est pas écrasé.

- [ ] **Step 1 : écrire les tests qui échouent**

```python
def test_meta_ao(tableau_mod):
    nb_rows, *_, title, href = tableau_mod.update_meta(2, 1, None, "appels-doffres")[:5]
    assert nb_rows == "1 appel d'offres (2 lignes et lots)"
    assert "7-Zip" in title

def test_download_ao_nom_fichier(tableau_mod, sans_abonnement): ...
    # filtre objet "24-1" → dcc.send_bytes avec filename commençant par "appels-doffres_" et ".xlsx"

def test_save_view_ao_table_name(tableau_mod, compte_abonne): ...
    # save_view(..., donnees="appels-doffres") → db.list_views(user, "tableau-appels-doffres") contient la vue

def test_mode_observatoire_desactive_en_ao(tableau_mod): ...
    # callback de contrôle du mode avec "appels-doffres" → disabled=True, value=False, infobulle exacte

def test_lien_filtrer_acheteur_ao():
    rows, _, _ = fetch_grid_page(APPELS_DOFFRES, None, None, 0, 10, operateurs=False)
    assert any("donnees=appels-doffres" in r["acheteur_nom"] for r in rows)
```

- [ ] **Step 2 : FAIL.** - [ ] **Step 3 : implémenter.** - [ ] **Step 4 :** `uv run pytest -q` → PASS. - [ ] **Step 5 : commit** « /tableau : outils en mode appels d'offres (#152) »

---

### Task 8 : fiche acheteur

**Files :**

- Modify : `src/pages/acheteur.py` (layout : menu, store, titre de grille dynamique `id="acheteur_grid_titre"`, modale de colonnes reconstruite ; `download_acheteur_data`, `update_download_button_acheteur`), `src/utils/entity_grid.py` (`register_entity_grid_callbacks` : clé `donnees` dans l'id pattern-matching, `State` ou `Input` du menu, stores par jeu), `src/pages/titulaire.py` (le jeu `ATTRIBUTIONS` est fixé : `register_entity_grid_callbacks("titulaire", menu=False)`)
- Test : `tests/test_entity_grid.py`, `tests/test_acheteur_donnees.py` (création), `tests/test_acheteur_donnees_selenium.py` (création)

**Interfaces :**

- Consumes : tâche 2 (`entity_scope(jeu, …)`, `build_entity_grid(jeu, …)`), tâche 6 (`hidden_columns_du_jeu`, `store_avec_hidden_columns`).
- Produces :
  - `register_entity_grid_callbacks(org_type: str, *, menu: bool) -> None`. Avec `menu=True`, l'id de grille est `{"type", "entity_id", "year", "donnees"}`. Avec `menu=False`, l'id actuel reste à 3 clés ;
  - `export_fiche_acheteur(acheteur_id: str, annee: str | None) -> tuple[str, Callable[[BinaryIO], None]]`, dans `acheteur.py`, qui renvoie (extension, écrivain).

Comportement (spec §4) :

- `acheteur-donnees` (Dropdown, `clearable=False`) est placé à droite de `.table-toolbar`. `acheteur-donnees-persiste` est un Store local.
- Ouverture de la fiche : la valeur locale est utilisée, sauf si `count_marches(ATTRIBUTIONS, "acheteur_id = ?", [id]) == 0`. Dans ce cas, la grille s'ouvre en AO sans écrire le store.
- Le titre de grille vaut « Derniers marchés publics attribués » ou « Derniers appels d'offres publiés ».
- `entity-grid-columns-state` et `acheteur-hidden-columns` sont lus et écrits par jeu, via les helpers de la tâche 6. Pour `titulaire`, le format est inchangé (liste, attributions seules).
- « Télécharger toutes les données » produit un xlsx à deux feuilles, « Attributions » et « Appels d'offres ». Les deux feuilles sont écrites dans un même `xlsxwriter.Workbook` en étendant `write_styled_excel(df, buffer, worksheet)` en `write_styled_excel_sheets(sheets: dict[str, pl.DataFrame], buffer)` (`write_styled_excel` devient un appel à un seul élément). Si l'une des feuilles dépasse `EXCEL_MAX_ROWS`, le bouton produit un zip contenant `attributions.csv` et `appels-doffres.csv` (`zipfile`, `write_csv`). Le nom de fichier est `colibre_<acheteur_nom>_<date>.<xlsx|zip>`. Le bouton est actif si l'un des deux jeux a des lignes.

- [ ] **Step 1 : écrire les tests qui échouent**

```python
def test_entity_scope_annee_par_jeu():
    assert 'YEAR("datePublicationInitiale") = ?' in entity_scope(APPELS_DOFFRES, "acheteur", "123", "2026")[0]

def test_fetch_entity_page_ao():
    resp, total, unique = fetch_entity_page(APPELS_DOFFRES, "acheteur", "123", None, {"startRow": 0, "endRow": 100}, operateurs=False)
    assert (total, unique) == (2, 1)

def test_export_fiche_deux_feuilles():
    ext, ecrire = export_fiche_acheteur("123", None)
    buf = io.BytesIO(); ecrire(buf)
    assert ext == "xlsx" and set(openpyxl.load_workbook(buf).sheetnames) == {"Attributions", "Appels d'offres"}

def test_export_fiche_zip_au_dela_du_seuil(monkeypatch):
    monkeypatch.setattr("src.pages.acheteur.EXCEL_MAX_ROWS", 1)
    ext, ecrire = export_fiche_acheteur("123", None)
    buf = io.BytesIO(); ecrire(buf)
    assert ext == "zip" and set(zipfile.ZipFile(buf).namelist()) == {"attributions.csv", "appels-doffres.csv"}

def test_fiche_acheteur_ao_seul_sans_erreur():
    # appeler update_acheteur_infos, update_acheteur_stats, update_acheteur_map,
    # get_top_titulaires, update_acheteur_distance_histogram avec "/acheteurs/999"
    # → aucune exception ; le callback de grille choisit "appels-doffres"
```

`openpyxl` : vérifier sa présence dans `uv.lock`. S'il manque, lire les feuilles avec `pl.read_excel(buf, sheet_id=0)`, qui renvoie un dict.

- [ ] **Step 2 : FAIL.**
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : écrire le test Selenium** `test_choix_ao_persiste_apres_rechargement(dash_duo)` :
  1. ouvrir `/acheteurs/123` et choisir « Appels d'offres » ;
  2. `#acheteur_nb_rows` contient « 1 appel d'offres (2 lignes et lots) » ;
  3. recharger : le menu vaut toujours « Appels d'offres » et le titre de grille vaut « Derniers appels d'offres publiés » ;
  4. vérifier que `tests/test_main.py::test_002_filter_persistence` passe toujours.
- [ ] **Step 5 : lancer les tests** : `uv run pytest tests/test_acheteur_donnees.py tests/test_acheteur_donnees_selenium.py tests/test_main.py tests/test_entity_grid.py tests/test_entity_grid_datasource.py -q -m "selenium or not selenium"` → PASS ; puis `uv run pytest -q`.
- [ ] **Step 6 : commit** « Fiche acheteur : appels d'offres et téléchargement complet (#152) »

---

## Vérification finale

- `uv run pytest -q` : tout passe, à part l'échec préexistant connu.
- `uv run pytest -q -m selenium` : tout passe.
- Fumée sur les données réelles :
  1. avec `DATA_AO_PARQUET_PATH=/tmp/ao.parquet`, `REBUILD_DUCKDB=true` et le parquet DECP de production, lancer `uv run run.py` ;
  2. ouvrir `/tableau?donnees=appels-doffres` : le compteur affiche « 274 134 appels d'offres (728 787 lignes et lots) » si le parquet n'a pas changé ;
  3. ouvrir une fiche acheteur présente seulement dans les AO ;
  4. vérifier que `/marches/<uid>` redirige en 301.
