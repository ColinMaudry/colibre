# Intégration des appels d'offres (#152) : design

Issue : [#152](https://github.com/ColinMaudry/colibre/issues/152).

## Objectif

Rendre les appels d'offres (AO) BOAMP et JOUE, publiés par decp-processing, consultables dans colibre au même titre que les attributions (DECP) :

- page `/tableau` : un menu permet de choisir le jeu affiché ;
- fiches `/acheteurs/<id>` : même menu sur la grille ;
- acheteurs : fusion des acheteurs des AO avec ceux des attributions.

Sources :

- données : `deao.parquet`, <https://www.data.gouv.fr/api/1/datasets/r/8de01622-676d-47b1-a4d5-88fb3ccea161> ;
- schéma TableSchema : <https://www.data.gouv.fr/api/1/datasets/r/c02f36c5-2b7c-44c8-8ae1-9a722d91fabc> ;
- CSV complet : `deao.csv.gz`, ressource `df846468-6748-46cd-a6ff-d84a065efa10`.

## Constats sur les données (parquet mesuré le 2026-11-19)

- 728 787 lignes. Une ligne correspond à un lot, et `uid` (`<sourceDataset>_<id>_<lotId>`) est unique.
- 274 134 AO distincts, identifiés par le couple (`sourceDataset`, `id`).
- Sources : `boamp` 634 656 lignes, `joue` 94 131 lignes.
- Statuts : environ 23 000 lignes `ouvert` et 700 000 `clos`, le reste `annule` ou `pre-information`. Le statut est calculé par decp-processing au jour du traitement.
- `acheteur_id` est nul sur 5,4 % des lignes. Il y a 17 403 SIRET d'acheteurs, dont 6 069 absents des DECP.
- Aucune colonne titulaire : un AO n'a pas encore de lauréat.
- Pas de clé de jointure AO ↔ attribution.
- Types non gérés aujourd'hui :
  - listes : `techniques`, `infosRectificatifs`, `avisLies` ;
  - date-heure avec fuseau : `dateLimiteReponse` ;
  - booléens natifs.
- Cinq colonnes sont nulles à 100 % : `considerationsSociales`, `considerationsEnvironnementales`, `marcheReserve`, `variantes`, `groupementCommandes`. Elles sont conservées, au cas où la source les remplirait plus tard.
- `urlAvis` est rempli à 100 %, `urlConsultation` à 79 %.
- Couverture : depuis le 2024-01-04.

## Décisions

| Sujet                                  | Décision                                                                                                                                                                           |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Architecture                           | Registre de jeux de données, passé en paramètre obligatoire dans toute la couche requêtes/grille                                                                                   |
| Nom des tables                         | `decp` est renommée `attributions` ; la nouvelle table s'appelle `appels_doffres`                                                                                                  |
| Fiche titulaire                        | Pas de menu (pas de titulaire dans les AO)                                                                                                                                         |
| Acheteurs AO seulement                 | Apparaissent dans la recherche d'accueil et ont une fiche ; pages SEO et sitemap inchangés                                                                                         |
| Recherche d'accueil                    | Colonnes identifiants supprimées, « Marchés » renommée « Attributions », nouvelle colonne « Appels d'offres » (AO ouverts) ; tri toujours par attributions décroissantes           |
| Loupe d'une ligne AO                   | Lien vers `urlAvis`, nouvel onglet ; pas de page détail AO. `urlAvis` n'est pas proposée comme colonne de la grille, mais figure dans les exports                                  |
| Page détail d'une attribution          | `/marches/<uid>` devient `/attributions/<uid>` ; l'ancienne URL redirige en HTTP 301                                                                                               |
| Conversions des types AO               | Comme pour les attributions : booléens → « oui »/« non », listes → chaîne séparée par des virgules, `dateLimiteReponse` → date (jour, heure de Paris), l'heure n'est pas conservée |
| Téléchargement complet                 | Lien vers les `.csv.gz` de data.gouv pour les deux jeux, avec une mention dans l'infobulle pour l'ouvrir avec 7-Zip                                                                |
| Compteur AO                            | « N appels d'offres (M lignes et lots) »                                                                                                                                           |
| État initial de la grille AO           | Aucun filtre, tri par `datePublicationInitiale` décroissante                                                                                                                       |
| Vues sauvegardées                      | Une vue appartient à un jeu (`table_name`)                                                                                                                                         |
| API REST, MCP, observatoire, pages SEO | Hors périmètre : restent sur les attributions (seuls les liens vers `/attributions/<uid>` y sont mis à jour)                                                                       |
| Documentation                          | `CLAUDE.md` mis à jour ; `CHANGELOG.md`, `/projet/donnees` et mode d'emploi non modifiés (pris en charge par Colin)                                                                |

## 1. Données

### Configuration

Nouvelles variables d'environnement, ajoutées dans `.template.env`, dans `pyproject.toml` (`[tool.pytest.ini_options] env`) et dans `tests/conftest.py` :

| Variable               | Valeur de `.template.env`                                                                                                                                          | Tests                                             |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------- |
| `DATA_AO_PARQUET_PATH` | `https://www.data.gouv.fr/api/1/datasets/r/8de01622-676d-47b1-a4d5-88fb3ccea161`                                                                                   | `tests/test_ao.parquet`, généré par le conftest   |
| `DATA_AO_SCHEMA_PATH`  | `https://www.data.gouv.fr/api/1/datasets/r/c02f36c5-2b7c-44c8-8ae1-9a722d91fabc`                                                                                   | retirée par le conftest, comme `DATA_SCHEMA_PATH` |
| `DATA_AO_SCHEMA_CACHE` | `./schema_ao.cache.json`                                                                                                                                           | copie jetable de `tests/schema_ao.fixture.json`   |
| `DISPLAYED_COLUMNS_AO` | `"objet, lotIntitule, acheteur_nom, statut, dateLimiteReponse, datePublicationInitiale, type, procedure, montantEstime, acheteur_departement_code, sourceDataset"` | même valeur                                       |

`get_data_schema()` (`src/utils/data.py`) reçoit les noms des variables de chemin et de cache en paramètres. Le fonctionnement reste le même : schéma distant, avec repli sur le cache.

`DISPLAYED_COLUMNS` reste, sans changement de nom, la liste des colonnes visibles par défaut pour les attributions : rien à modifier dans le `.env` des serveurs. `DISPLAYED_COLUMNS_AO` est son équivalent pour les AO, lu de la même façon par `get_default_hidden_columns`. Si elle est absente, on retombe sur la valeur indiquée ci-dessus.

### Construction de la base (`src/db.py`)

- La table `decp` devient `attributions`. Toutes les requêtes sont migrées : `src/db.py`, `src/utils/data.py`, `src/api/routes.py` (y compris `/health`) et les tests.
- `build_database` crée aussi la table `appels_doffres` à partir d'un loader `_load_ao_frame()`, sur le modèle de `_load_source_frame` (renommé `_load_attributions_frame`). Ce loader :
  - trie par `datePublicationInitiale DESC, uid DESC` (nulls en dernier) ;
  - convertit les booléens en « oui »/« non », comme pour les attributions ;
  - convertit les listes en chaînes jointes par `", "`, la forme déjà utilisée par `techniques` dans les attributions, ce qui rend les filtres texte compatibles ;
  - convertit `dateLimiteReponse` en date (`pl.Date`) : on prend le jour à l'heure de Paris (`convert_time_zone("Europe/Paris")` puis `.dt.date()`). L'heure n'est pas conservée, elle reste lisible dans l'avis. Toutes les dates AO sont ainsi de type `pl.Date`, comme `dateNotification`, et ont le même filtre et le même affichage ;
  - remplace un `acheteur_nom` nul par `[Inconnu de l'INSEE (<id>)]`, seulement si `acheteur_id` n'est pas nul.
- Colonnes techniques de `appels_doffres` : celles de `NORMALIZED_COLUMNS` présentes dans la table, soit `objet_normalise` et `acheteur_nom_normalise`. `NORMALIZED_COLUMNS` reste une constante globale : un filtre ne vise que des colonnes du schéma du jeu affiché, et `titulaire_nom` n'existe pas dans le schéma AO.
- `should_rebuild` reconstruit la base si l'un des deux parquets est plus récent qu'elle.
- `SCHEMA_VERSION` passe à 5, avec la ligne d'historique « 5 : #152 renomme decp en attributions, ajoute appels_doffres ».
- Si le parquet AO est illisible, la construction échoue. `_ensure_database` réutilise alors l'ancienne base, comme aujourd'hui.

### Fusion des acheteurs

`build_org_frame("acheteur")` fait l'union des acheteurs des deux tables :

- une ligne par `acheteur_id`. Pour les colonnes `acheteur_*` communes aux deux schémas (nom, catégorie, commune, département, région), la valeur issue des attributions prime ; à défaut, on prend celle des AO ;
- les lignes AO dont `acheteur_id` est nul sont exclues ;
- « Attributions » : nombre de lignes dans `attributions`, ce qui correspond à l'actuelle colonne « Marchés » ;
- « Appels d'offres » : nombre d'AO distincts (`sourceDataset`, `id`) au statut `ouvert` ;
- `recherche_normalisee` est calculée comme aujourd'hui.

`build_org_frame("titulaire")` ne change pas, sauf le renommage de « Marchés » en « Attributions ».

Les tables SEO `acheteurs_departement`, `acheteurs_marches`, `titulaires_*` et le sitemap restent construits depuis `attributions` seule.

## 2. Registre des jeux de données (`src/datasets.py`)

```python
@dataclass(frozen=True)
class JeuDeDonnees:
    cle: str                         # "attributions" | "appels-doffres" (valeur du paramètre URL)
    libelle: str                     # "Attributions" | "Appels d'offres"
    table: str                       # "attributions" | "appels_doffres"
    schema: pl.Schema                # colonnes visibles, lues dans la table (colonnes techniques exclues)
    data_schema: OrderedDict         # TableSchema + colonne virtuelle "marche" (titre « Marché » | « Avis »)
    colonne_date: str                # "dateNotification" | "datePublicationInitiale"
    tri_defaut: str                  # ORDER BY par défaut
    colonnes_visibles: tuple[str, ...]
    sql_compte_unique: str           # 'COUNT(DISTINCT uid)' | 'COUNT(DISTINCT ("sourceDataset", id))'
    unites: tuple[tuple[str, str], tuple[str, str]]
    # ((« marché », « marchés »), (« ligne », « lignes »))
    # | ((« appel d'offres », « appels d'offres »), (« ligne et lot », « lignes et lots »))
    # singulier pour 0 et 1, pour les deux jeux : « 1 marché (1 ligne) » remplace « 1 marchés (1 lignes) »
    url_csv_complet: str
    table_vues: str                  # "tableau" | "tableau-appels-doffres"
    prefixe_fichier: str             # "decp" | "appels-doffres"
    colonnes_hors_grille: tuple[str, ...]  # () | ("urlAvis",)
    persistence: bool | str          # True | "appels-doffres" (valeur de `persistence` de tableau_grid)
```

- `ATTRIBUTIONS` et `APPELS_DOFFRES` sont construits à l'import, après `_ensure_database`.
- `JEUX = {jeu.cle: jeu}`.
- `jeu_depuis_cle(valeur)` retombe sur `ATTRIBUTIONS` pour `None` ou une valeur inconnue.
- La loupe dépend du jeu, dans `postprocess_page` :
  - attributions : `/attributions/<uid>` ;
  - AO : `urlAvis`, avec `target="_blank"` et `rel="noopener"`.
- `colonnes_hors_grille` : ces colonnes ne sont ni dans `grid_column_defs`, ni dans le sélecteur de colonnes, ni dans les pastilles de filtre. `fetch_grid_page` les sélectionne quand même, parce que la loupe en a besoin. Les exports filtrés les ajoutent toujours, quelles que soient les colonnes masquées.
- Colonnes AO visibles par défaut : lues dans `DISPLAYED_COLUMNS_AO` (voir section 1).
- `src.db.schema` et `src.utils.data.DATA_SCHEMA`, aujourd'hui des globaux importés par valeur, sont remplacés par `ATTRIBUTIONS.schema` et `ATTRIBUTIONS.data_schema` chez les appelants hors périmètre : API, MCP, observatoire, SEO.

### Paramètre obligatoire

Ces fonctions reçoivent le jeu en paramètre obligatoire. Tous les appelants sont migrés, dans `src` et dans les tests, sans valeur par défaut :

- `src/db.py` : `query_marches`, `count_marches`, `count_unique_marches`, `aggregate_marches`, `count_aggregate` ;
- `src/utils/grid.py` : `fetch_grid_page`, `export_dataframe`, `_cached_count`, `_cached_unique_count` (la table fait partie de la clé de cache), `grid_column_defs` ;
- `src/utils/table.py` : `postprocess_page`, `get_default_hidden_columns`, `hidden_columns_from_selection`, `selection_from_hidden_columns`. La constante `COLUMNS` est supprimée ;
- `src/figures.py` : `make_column_picker` ;
- `src/utils/filter_pills.py` : `describe_filter` ;
- `src/saved_views/resolve.py` : `resolve_vue_param`, `vue_autorise_operateurs` ;
- `src/utils/entity_grid.py` : `entity_scope`, `fetch_entity_page`, `export_entity_dataframe`, `build_entity_grid`.

Ajustement de la grille : `format_values` formate `montantEstime` en euros, comme `montant`. Aucun nouveau type de colonne à gérer : après conversion par le loader, les colonnes AO sont des chaînes, des nombres ou des `pl.Date`.

## 3. Page `/tableau`

### Menu

- Composant `dcc.Dropdown(id="tableau-donnees", clearable=False, searchable=False)`, aligné à droite dans `.table-toolbar`.
- Options : « Attributions » (`attributions`) et « Appels d'offres » (`appels-doffres`).
- Store associé : `dcc.Store(id="tableau-donnees-persiste", storage_type="local")`.

### Choix du jeu au chargement

L'ordre de priorité est le suivant :

1. `?donnees=` s'il est valide ;
2. le jeu de la vue `?vue=`, déduit de son `table_name` ;
3. la valeur du store local ;
4. `attributions`.

`?acheteur_id=` s'applique au jeu retenu. Pour `?titulaire_id=`, le jeu est forcé à `attributions`, même si `?donnees=appels-doffres` est présent.

Cette résolution est une fonction pure, testée unitairement.

### Au changement du menu

- Un callback client met à jour `donnees` dans l'URL avec `history.replaceState`. Les autres paramètres sont conservés, il n'y a ni rechargement ni nouvelle entrée d'historique.
- Le même callback écrit le store local.

### Une seule grille, un état par jeu

- L'id `tableau_grid` reste fixe : 21 callbacks en dépendent.
- `persistence` dépend du jeu (`jeu.persistence`) : `True` pour les attributions, ce qui conserve la clé localStorage actuelle (`tableau_grid.filterModel.true`) et donc les filtres et colonnes déjà enregistrés ; `"appels-doffres"` pour les AO. `figures.ag_grid` accepte `persistence: bool | str`.
- La clé localStorage de Dash est `id.prop.JSON(persistence)`. Quand `persistence` change par callback, `prunePersistence` (`dash_renderer`) restaure l'état sauvegardé pour la nouvelle valeur. On l'a vérifié dans `dash_renderer.dev.js`. Résultat : en basculant d'un jeu à l'autre, on retrouve les filtres et les colonnes de chaque jeu.
- Le callback de bascule écrit `persistence`, `columnDefs` (`grid_column_defs(jeu, …)`) et le tri par défaut dans le même aller-retour, puis un callback client vide le cache du modèle infini (`api.purgeInfiniteCache()`) pour recharger les lignes.
- Le jeu de la grille fait foi : `get_rows_tableau` lit `State("tableau_grid", "persistence")`, ce qui garantit que les lignes demandées correspondent aux `columnDefs` affichées, même pendant la restauration du menu. `update_meta`, `download_data`, `reset_view`, `save_view`, les vues et les pastilles lisent `State("tableau-donnees", "value")`.
- `?donnees=` est lu côté serveur par `layout(**query)` : la grille est rendue d'emblée avec le bon jeu. Seule la valeur locale (non visible du serveur) entraîne une bascule après le premier rendu.
- `tableau-hidden-columns` devient un dictionnaire `{cle_jeu: [colonnes]}`. Une valeur existante au format liste est lue comme celle des attributions.

### Outils en mode AO

- Compteur : « N appels d'offres (M lignes et lots) ».
- Téléchargement :
  - sans filtre : lien vers `deao.csv.gz` sur data.gouv, comme le lien actuel vers `decp.csv.gz` pour les attributions. Pour les deux jeux, l'infobulle du bouton précise : « Fichier compressé (.gz) : sous Windows, l'ouvrir avec 7-Zip » ;
  - avec filtre : export local en Excel, ou en CSV au-delà de `EXCEL_MAX_ROWS`, fichier `appels-doffres_<date>.<ext>`.
- Vues : `table_name = "tableau-appels-doffres"`. Le menu « Mes vues » et la liste « écraser » ne montrent que les vues du jeu affiché. La page Compte › Vues liste les deux jeux et indique le jeu de chaque vue.
- Mode observatoire : l'interrupteur est désactivé et forcé à « off », avec l'infobulle « Pas encore disponible pour les appels d'offres ». La préférence locale du mode est conservée et s'applique de nouveau au retour sur les attributions.
- Texte d'introduction et JSON-LD `dataset_jsonld` : une variante par jeu. Le mode d'emploi n'est pas modifié.
- Liens organisme : en AO, le raccourci « filtrer cet acheteur dans le Tableau » produit `/tableau?acheteur_id=<id>&donnees=appels-doffres`.

## 4. Fiche `/acheteurs/<id>`

### Menu et persistance

- Composant `dcc.Dropdown(id="acheteur-donnees")`, aligné à droite de la barre d'outils de la grille.
- Store associé : `dcc.Store(id="acheteur-donnees-persiste", storage_type="local")`. La valeur est commune à toutes les fiches acheteur, sans paramètre URL.

### Grille

- `_build_grid` prend le menu en Input.
- L'id pattern-matching devient `{type, entity_id, year, donnees}`, ce qui persiste un filtre par jeu.
- `entity-grid-columns-state` et `acheteur-hidden-columns` deviennent des dictionnaires indexés par jeu. Les anciennes valeurs sont lues comme celles des attributions.
- `entity_scope` filtre l'année sur `jeu.colonne_date`. Les options du sélecteur d'année ne changent pas (2018 à l'année en cours) : une année sans AO donne une grille vide.
- Titre de la grille : « Derniers marchés publics attribués » ou « Derniers appels d'offres publiés ».
- L'export filtré de la grille suit le jeu.

### Bouton « Télécharger toutes les données »

- Le bouton produit un fichier Excel à deux feuilles, « Attributions » et « Appels d'offres ». Chaque feuille est filtrée sur l'acheteur et, si une année est choisie, sur la colonne de date de son jeu.
- Si l'une des deux feuilles dépasse `EXCEL_MAX_ROWS`, le bouton produit à la place une archive ZIP contenant deux CSV : `attributions.csv` et `appels-doffres.csv`.
- Nom du fichier : `colibre_<acheteur_nom>_<date>.<xlsx|zip>`.

### Acheteur présent seulement dans les AO

- La grille s'ouvre en AO, sans écraser la préférence locale.
- Les statistiques, la carte et le top des titulaires affichent leur état vide habituel.
- Le titre et la description de la page viennent de `DF_ACHETEURS`, qui contient désormais cet acheteur.

## 5. Fiche `/titulaires/<id>`

Pas de menu. Les seuls changements sont la migration des signatures (`ATTRIBUTIONS` explicite) et le renommage de « Marchés » en « Attributions » s'il est affiché.

## 6. Recherche d'accueil (`src/pages/recherche.py`, `src/utils/search.py`)

- Les colonnes identifiant acheteur et identifiant titulaire sont supprimées des résultats.
- « Marchés » devient « Attributions ».
- La colonne « Appels d'offres » (AO ouverts) est ajoutée aux résultats des acheteurs.
- Les résultats restent triés par « Attributions » décroissantes. Un acheteur présent seulement dans les AO a 0 attribution.

## 7. Tests

### Données de test

`tests/conftest.py` génère `tests/test_ao.parquet` avec 4 lignes :

- 2 lots (`lotId` 1 et 2) du même AO de l'acheteur `123`, déjà présent dans les attributions, dont un `ouvert` et un `clos` ;
- 1 lot d'un acheteur présent seulement dans les AO, au statut `ouvert` ;
- 1 lot sans `acheteur_id`.

Le jeu contient au moins une liste non vide, un booléen et une `dateLimiteReponse`. On ajoute aussi la fixture `tests/schema_ao.fixture.json`, restreinte aux colonnes générées.

### Tests unitaires

- Transformations du loader AO : listes jointes, booléens oui/non, `dateLimiteReponse` convertie en date de Paris (un instant à 23 h 30 UTC donne le jour suivant), nom inconnu.
- Fusion des acheteurs :
  - le SIRET partagé donne une seule ligne ;
  - le SIRET nul est exclu ;
  - l'acheteur AO seul est présent avec 0 attribution ;
  - le compteur d'AO ouverts compte les AO, pas les lots.
- `fetch_grid_page`, `export_dataframe` et compteurs par jeu : « 1 appel d'offres (2 lignes et lots) » pour l'acheteur `123`.
- Cache : le même `where` sur les deux tables donne deux comptes distincts.
- Résolution du jeu au chargement : priorité URL > vue > local > défaut, valeur invalide, `titulaire_id`.
- Vues filtrées par `table_name`.
- Loupe AO : lien `urlAvis` en nouvel onglet. `urlAvis` est absente de `grid_column_defs` et du sélecteur de colonnes, mais présente dans l'export filtré.
- Loupe attributions : lien `/attributions/<uid>`. `GET /marches/<uid>?x=1` répond 301 vers `/attributions/<uid>?x=1`.
- `should_rebuild` : le parquet AO plus récent déclenche la reconstruction.
- Téléchargement complet de la fiche acheteur : Excel à deux feuilles, ZIP au-delà du seuil (seuil abaissé par monkeypatch).

### Tests Selenium

- `/tableau` :
  - on filtre en attributions, on bascule en AO, on filtre, puis on revient ;
  - chaque jeu retrouve son filtre ;
  - l'URL contient `donnees=appels-doffres` ;
  - après rechargement sans paramètre, le jeu stocké en local est rétabli.
- Fiche acheteur `123` : le choix AO persiste après rechargement.

### Tests existants

Migration des appels : jeu explicite, table `attributions`, `SCHEMA_VERSION` 5 dans `tests/test_schema_version.py`. Les tests de la recherche suivent les nouvelles colonnes.

## 8. Page détail d'une attribution

- `src/pages/marche.py` : `path_template` passe de `/marches/<uid>` à `/attributions/<uid>`. Le `@id` du JSON-LD suit.
- Redirection : route Flask `@app.server.route("/marches/<path:uid>")` dans `src/app.py`, sur le modèle de `/a-propos`. Elle répond 301 vers `/attributions/<uid>` et conserve la chaîne de requête.
- Liens internes mis à jour :
  - `src/utils/table.py` : loupe, liens `id` et `uid` ;
  - `src/seo/routes.py` : liste des marchés d'un organisme ;
  - `src/mcp/queries.py` : champ `lien` ;
  - commentaire de `src/not_found.py`.

Les liens absolus `https://colibre.fr/marches/…` de `src/pages/projet/donnees.py` ne sont pas modifiés : la redirection 301 les couvre.

## 9. Documentation

`CLAUDE.md` :

- section Data layer : deux tables (`attributions`, `appels_doffres`), nouvelles variables `DATA_AO_*` et `DISPLAYED_COLUMNS_AO`, registre `src/datasets.py` avec le jeu passé en paramètre obligatoire ;
- tableau des pages : `marche.py` est servie sur `/attributions/<uid>`.

## Hors périmètre

- API REST et connecteur IA (MCP), hors mise à jour du lien `/attributions/<uid>`.
- Observatoire, y compris le mode observatoire du tableau en AO.
- Pages SEO par département et sitemap.
- Page détail d'un AO.
- Rapprochement entre un AO et ses attributions.
- AO sur les fiches titulaires.
- `CHANGELOG.md`, `/projet/donnees` et mode d'emploi : pris en charge par Colin.
