# Alertes email sur les vues sauvegardées : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** un abonné active une alerte quotidienne ou hebdomadaire sur une vue
sauvegardée ; un flow Prefect envoie chaque matin ouvré, via Brevo, les lignes
nouvelles ou modifiées de la vue.

**Architecture:** l'état de l'alerte vit dans deux colonnes de `saved_views`.
`src/alertes/` contient des fonctions pures (sélection DuckDB, rendu Jinja2,
exécution) testables sans Prefect ; `flow.py` et `deployment.py` sont les
seuls modules qui importent `prefect`, installé par l'extra `alertes`.

**Tech Stack:** Python, SQLite, DuckDB, Polars, Jinja2 (fourni par Flask),
Brevo (`brevo-python`), Prefect 3.9, Dash + dash-bootstrap-components.

**Spec:** `docs/superpowers/specs/2026-12-08-alertes-vues-design.md`

## Global Constraints

- Imports applicatifs toujours en `src.…`.
- Aucun module importé par l'app web n'importe `prefect` ; seuls
  `src/alertes/flow.py` et `src/alertes/deployment.py` le font.
- Repères stockés et comparés en chaînes ISO 8601 UTC
  (`datetime.astimezone(timezone.utc).isoformat()`) ; en SQL :
  `CAST(? AS TIMESTAMPTZ)`. Ne jamais `fetchone()` une valeur `TIMESTAMPTZ` :
  DuckDB exige alors `pytz`, absent du venv ; lire via `.pl()`.
- Fréquences : `"quotidienne"`, `"hebdomadaire"` ; `NULL` = pas d'alerte.
- 30 lignes maximum par tableau (`LIMITE_LIGNES = 30`).
- Planification : `Cron("0 8 * * 1-5", timezone="Europe/Paris")`, workpool
  Process `colibre`, déploiement `colibre-alertes-vues`.
- Variables : `PREFECT_API_URL`, `PREFECT_API_AUTH_STRING`.
- URLs absolues en `https://{DOMAIN_NAME}` (`src.utils.DOMAIN_NAME`), comme
  `build_view_url`.
- Textes en français ; accords via `src.utils.pluriel.accorder`.
- Avant chaque `git add` : `uv run pre-commit run --files <fichiers>`.
- Suite de référence : 1 échec attendu,
  `tests/mcp/test_account_page.py::test_prompt_tips_mentions_columns_and_examples`.

## Écarts assumés avec la spec

- Fixtures : au lieu d'étendre `tests/conftest.py` (le parquet de test est
  partagé par toute la suite), `tests/alertes/conftest.py` fournit une DuckDB
  en mémoire substituée à `src.db.conn`.
- Flow : la boucle vit dans `executer_alertes` (pur, testé sans Prefect) ;
  `flow.py` l'enveloppe et échoue s'il y a des échecs. Pas de `@task` par vue.
- Le callback Dash reste mince ; on teste `changer_alerte` et le rendu de la
  ligne, comme les tests existants de `/compte/vues`.
- Paramètre du flow nommé `jour` (et non `date`) pour ne pas masquer
  `datetime.date`.

## Review Focus

1. Vue au format pré-migration (`query` non JSON) ou `table_name` inconnu :
   l'alerte est ignorée (journalisée), pas comptée en échec, sinon le flow
   finirait `Failed` tous les jours. Test dans la tâche 5.
2. Alerte active avec `alerte_repere` nul (activée sur une table vide) :
   le premier passage pose le repère sans rien envoyer. Test dans la tâche 5.
3. Contenu hostile dans `objet` ou le nom de la vue (`<script>`, `|`,
   `[x](y)`) : échappé en HTML, `|` échappé en markdown. Test dans la tâche 4.
4. Champs nuls (`acheteur_id`, `montant_rationalise`, `lotId`,
   `lotIntitule`, `dateLimiteReponse`, `lieuExecution_code`) : cellule vide
   ou sans lien, jamais « None ». Test dans la tâche 4.
5. Désactivation puis réactivation : le repère est recalculé à la
   réactivation, l'historique de la période désactivée n'est pas envoyé.
   Test dans la tâche 6.

---

### Task 1: Envoi d'un email HTML + texte

**Files:**

- Modify: `src/auth/mailer.py`
- Test: `tests/auth/test_mailer.py`

**Interfaces:**

- Produces: `send_html(to: str, subject: str, html: str, text: str) -> None`

- [ ] **Step 1: Write the failing test** (réutiliser la fixture `fake_client`)

```python
def test_send_html(fake_client):
    mailer.send_html("a@b.c", "Objet", "<p>Corps</p>", "Corps")
    call = fake_client.transactional_emails.calls[0]
    assert call["subject"] == "Objet"
    assert call["html_content"] == "<p>Corps</p>"
    assert call["text_content"] == "Corps"
    assert call["to"][0].email == "a@b.c"
    assert call["sender"].email == "noreply@colibre"
    assert "template_id" not in call
    assert call["headers"] == {"X-Sib-Sandbox": "drop"}
```

- [ ] **Step 2:** `uv run pytest tests/auth/test_mailer.py::test_send_html -v` → FAIL (`AttributeError: send_html`).
- [ ] **Step 3: Implement `send_html`.** Factoriser le mode sandbox de
      `_send_template` (journalisation + en-tête) dans un helper partagé ; même
      `except ApiError: logger.exception(...); raise`.
- [ ] **Step 4:** `uv run pytest tests/auth/test_mailer.py -v` → PASS.
- [ ] **Step 5: Commit** `Mailer : envoi d'un email HTML et texte (#100)`.

### Task 2: Stockage de l'alerte

**Files:**

- Modify: `src/migrations.py` (fin de `_MIGRATIONS`), `src/saved_views/db.py`
- Test: `tests/saved_views/test_db.py`, `tests/test_migrations.py`

**Interfaces:**

- Produces (`src/saved_views/db.py`) :

  - `set_alerte(view_id: int, user_id: int, frequence: str | None, repere: str | None) -> None` — filtre `WHERE id = ? AND user_id = ?`.
  - `set_repere(view_id: int, repere: str) -> None`.
  - `list_alertes() -> list[sqlite3.Row]` — `SELECT v.*, u.email, u.email_verified FROM saved_views v JOIN users u ON u.id = v.user_id WHERE v.alerte_frequence IS NOT NULL ORDER BY v.id`.
  - `get()` et `list_views()` font déjà `SELECT *` : ils renvoient les nouvelles colonnes sans modification.

- [ ] **Step 1: Write the failing tests**

```python
def test_alerte_survit_a_l_ecrasement(users_db_path):
    # setup : init_schema auth + saved_views, create_user, upsert vue "V"
    db.set_alerte(view_id, uid, "quotidienne", "2026-12-01T07:00:00+00:00")
    db.upsert(uid, "tableau", "V", '{"ast": null}')
    row = db.get(view_id, uid)
    assert row["alerte_frequence"] == "quotidienne"
    assert row["alerte_repere"] == "2026-12-01T07:00:00+00:00"

def test_set_alerte_ignore_vue_d_un_autre(users_db_path):
    db.set_alerte(view_id, autre_uid, "quotidienne", "x")
    assert db.get(view_id, uid)["alerte_frequence"] is None

def test_list_alertes_joint_email(users_db_path):
    # deux vues, une seule avec alerte
    rows = db.list_alertes()
    assert [r["id"] for r in rows] == [vue_avec_alerte]
    assert rows[0]["email"] == "v@ex.fr"
    assert rows[0]["email_verified"] == 0
```

Dans `tests/test_migrations.py` : après `apply_pending()`,
`PRAGMA table_info(saved_views)` contient `alerte_frequence` et
`alerte_repere`.

- [ ] **Step 2:** `uv run pytest tests/saved_views/test_db.py tests/test_migrations.py -v` → FAIL.
- [ ] **Step 3: Implement.** Deux migrations SQL (une instruction chacune) :
      `("0018_add_alerte_frequence_to_saved_views", "ALTER TABLE saved_views ADD COLUMN alerte_frequence TEXT")`,
      `("0019_add_alerte_repere_to_saved_views", "ALTER TABLE saved_views ADD COLUMN alerte_repere TEXT")` ;
      mêmes colonnes dans `SCHEMA` ; les trois fonctions ci-dessus.
- [ ] **Step 4:** mêmes tests → PASS.
- [ ] **Step 5: Commit** `Vues : colonnes d'alerte et accès SQLite (#100)`.

### Task 3: Sélection des lignes nouvelles et modifiées

**Files:**

- Create: `src/alertes/__init__.py` (vide), `src/alertes/selection.py`
- Create: `tests/alertes/__init__.py`, `tests/alertes/conftest.py`, `tests/alertes/test_selection.py`

**Interfaces:**

- Produces (`src/alertes/selection.py`) :

  - `QUOTIDIENNE = "quotidienne"`, `HEBDOMADAIRE = "hebdomadaire"`, `LIMITE_LIGNES = 30`.
  - `est_due(frequence: str, jour: date) -> bool` — quotidienne : du lundi au vendredi ; hebdomadaire : lundi.
  - `repere_actuel(jeu: JeuDeDonnees) -> str | None` — `SELECT max(greatest(ajoute_le, modification_ajoutee_le)) AS r FROM {jeu.table}` via `src.db.get_cursor()` et `.pl()` ; ISO UTC ou `None` si table vide. (`greatest` ignore les `NULL` : vérifié sur DuckDB.)
  - `class VueIllisible(ValueError)`.
  - `@dataclass(frozen=True) class Selection: nombre: int; lignes: pl.DataFrame`.
  - `selectionner(jeu: JeuDeDonnees, query: str, repere: str, borne: str) -> tuple[Selection, Selection]` — (nouveaux, modifiés). Lève `VueIllisible` si `query` n'est pas un JSON objet.

- [ ] **Step 1: Fixture** `tests/alertes/conftest.py::con_alertes(monkeypatch)` :
      DuckDB `:memory:`, `src.db.configure_connection(con)`, tables `attributions`
      et `appels_doffres` avec seulement les colonnes lues par `selection` (voir
      Step 3) plus `ajoute_le TIMESTAMPTZ`, `modification_ajoutee_le TIMESTAMPTZ` ;
      `monkeypatch.setattr("src.db.conn", con)`. Repère des tests :
      `R0 = "2026-12-01T07:00:00+00:00"`, borne `R1 = "2026-12-02T07:00:00+00:00"`.
      Lignes d'attributions :

  - uid `A` : `ajoute_le` entre R0 et R1, deux titulaires (« Zeta », « Alpha »), `montant_rationalise` 500 ;
  - uid `B` : ajouté avant R0, `modification_ajoutee_le` entre R0 et R1 ;
  - uid `C` : ajouté et modifié avant R0 ;
  - uid `D` : ajouté après R1 ;
  - uid `E` : ajouté entre R0 et R1, `montant_rationalise` 50.
  - 35 lignes `N01…N35` ajoutées entre R0 et R1 dans un test dédié (fixture séparée ou insertion dans le test).
    Une ligne AO équivalente à `A` et une à `B` (`uid` `S_1_1`, `S_2_1`).

- [ ] **Step 2: Write the failing tests**

```python
VUE_VIDE = '{"ast": null, "columnState": []}'
VUE_MONTANT = json.dumps({"ast": {"t": "cond", "column": "montant_rationalise",
                                  "operator": "gt", "value": 100}})

def test_est_due():
    assert est_due("quotidienne", date(2026, 12, 4))       # vendredi
    assert not est_due("quotidienne", date(2026, 12, 5))   # samedi
    assert est_due("hebdomadaire", date(2026, 12, 7))      # lundi
    assert not est_due("hebdomadaire", date(2026, 12, 8))

def test_repere_actuel(con_alertes):
    assert repere_actuel(ATTRIBUTIONS) == <max des horodatages insérés, ISO UTC>

def test_fenetre_nouveaux_modifies(con_alertes):
    nouveaux, modifies = selectionner(ATTRIBUTIONS, VUE_VIDE, R0, R1)
    assert sorted(nouveaux.lignes["uid"]) == ["A", "E"] and nouveaux.nombre == 2
    assert modifies.lignes["uid"].to_list() == ["B"] and modifies.nombre == 1

def test_filtre_de_la_vue(con_alertes):
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_MONTANT, R0, R1)
    assert nouveaux.lignes["uid"].to_list() == ["A"]

def test_regroupement_titulaires(con_alertes):
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_MONTANT, R0, R1)
    titulaires = nouveaux.lignes["titulaires"][0]
    assert [t["nom"] for t in titulaires] == ["Alpha", "Zeta"]
    assert nouveaux.nombre == 1

def test_limite_30(con_alertes_35):
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_VIDE, R0, R1)
    assert nouveaux.nombre == 35 and nouveaux.lignes.height == 30

def test_ao(con_alertes):
    nouveaux, modifies = selectionner(APPELS_DOFFRES, VUE_VIDE, R0, R1)
    assert nouveaux.lignes["uid"].to_list() == ["S_1_1"]
    assert modifies.lignes["uid"].to_list() == ["S_2_1"]

def test_vue_illisible(con_alertes):
    with pytest.raises(VueIllisible):
        selectionner(ATTRIBUTIONS, "objet=ancien", R0, R1)
```

- [ ] **Step 3:** `uv run pytest tests/alertes/test_selection.py -v` → FAIL (module absent).
- [ ] **Step 4: Implement `selection.py`.**
  - Filtre : `ast_to_sql(ast_from_dict(json.loads(query).get("ast")), jeu.schema, operateurs=True)`.
  - Fenêtres (ajoutées en `AND` au filtre, paramètres en ISO) :
    nouveaux `ajoute_le > CAST(? AS TIMESTAMPTZ) AND ajoute_le <= CAST(? AS TIMESTAMPTZ)` ;
    modifiés `modification_ajoutee_le > CAST(? AS TIMESTAMPTZ) AND modification_ajoutee_le <= CAST(? AS TIMESTAMPTZ) AND ajoute_le <= CAST(? AS TIMESTAMPTZ)`.
  - Nombre : `src.db.count_unique_marches(jeu, where, params)`.
  - Lignes, attributions : sous-requête filtrée puis
    `GROUP BY uid`, `any_value(...) AS "<col>"` pour `objet`, `acheteur_id`,
    `acheteur_nom`, `acheteur_departement_code`, `lieuExecution_code`,
    `montant_rationalise`, `dateNotification` ;
    `list({'id': titulaire_id, 'nom': titulaire_nom, 'dep': titulaire_departement_code} ORDER BY titulaire_nom) AS titulaires` ;
    `ORDER BY {jeu.tri_defaut} LIMIT 30` (les alias rendent `tri_defaut` valide).
  - Lignes, AO : `uid`, `urlAvis`, `objet`, `lotId`, `lotIntitule`,
    `acheteur_id`, `acheteur_nom`, `acheteur_departement_code`,
    `lieuExecution_code`, `codeCPV`, `dateLimiteReponse`, `montantEstime`,
    `"datePublicationInitiale"` (pour le tri) ; `ORDER BY {jeu.tri_defaut} LIMIT 30`.
  - Colonnes par jeu : dictionnaire indexé par `jeu.cle`.
  - Exécution : `src.db.get_cursor().execute(sql, params).pl()`.
- [ ] **Step 5:** même commande → PASS.
- [ ] **Step 6: Commit** `Alertes : sélection des lignes nouvelles et modifiées (#100)`.

### Task 4: Rendu de l'email

**Files:**

- Create: `src/alertes/rendu.py`, `src/alertes/templates/alerte.html.j2`, `src/alertes/templates/alerte.md.j2`
- Test: `tests/alertes/test_rendu.py`

**Interfaces:**

- Consumes: `Selection`, `LIMITE_LIGNES` (tâche 3) ; `format_values` (`src/utils/table.py`) ; `build_view_url` (`src/saved_views/ui.py`) ; `DOMAIN_NAME`.
- Produces: `rendre_alerte(nom: str, token: str, jeu: JeuDeDonnees, nouveaux: Selection, modifies: Selection) -> tuple[str, str, str]` — (objet, html, texte).

- [ ] **Step 1: Write the failing tests.** Construire les `Selection` à la
      main (`pl.DataFrame` aux colonnes de la tâche 3).

```python
def test_objet_trois_cas():
    assert rendre_alerte("X", "t", ATTRIBUTIONS, sel(3), sel(0))[0] == \
        "3 nouvelles attributions pour la vue X"
    assert rendre_alerte("X", "t", ATTRIBUTIONS, sel(0), sel(1))[0] == \
        "1 attribution modifiée pour la vue X"
    assert rendre_alerte("X", "t", ATTRIBUTIONS, sel(3), sel(2))[0] == \
        "3 nouvelles attributions et 2 modifiées pour la vue X"
    assert rendre_alerte("X", "t", APPELS_DOFFRES, sel(1), sel(0))[0] == \
        "1 nouvel appel d'offres pour la vue X"
    assert rendre_alerte("X", "t", APPELS_DOFFRES, sel(2), sel(2))[0] == \
        "2 nouveaux appels d'offres et 2 modifiés pour la vue X"

def test_cellule_acheteur_lieu_ou_departement():
    # ligne 1 : lieuExecution_code "75056" -> "(lieu d'exécution : 75056)"
    # ligne 2 : lieuExecution_code None, acheteur_departement_code "35" -> "(35)"
    _, html, texte = rendre_alerte(...)
    assert "(lieu d'exécution : 75056)" in html and "(35)" in texte

def test_titulaires_trois_puis_autres():
    # 5 titulaires -> 3 noms puis "+2 autres"

def test_champs_nuls():
    # acheteur_id None -> nom sans lien ; montant, lot, date limite nuls
    _, html, texte = rendre_alerte(...)
    assert "None" not in html and "None" not in texte
    assert "/acheteurs/None" not in html

def test_voir_toutes_seulement_a_30():
    # sel(nombre=35, 30 lignes) -> "Voir toutes les données de la vue X" ;
    # sel(nombre=29, 29 lignes) -> absent

def test_echappement():
    # objet "<script>a</script> | [x](y)", nom de vue "A&B"
    _, html, texte = rendre_alerte("A&B", ...)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "A&amp;B" in html
    assert "\\|" in texte

def test_liens_absolus_et_formats():
    # /attributions/<uid>, /titulaires/<id>, lien de vue build_view_url,
    # montant 1234.56 -> "1 234,56 €", dateNotification 2026-06-15 -> "15/06",
    # pied « Gérer mes alertes » -> https://{DOMAIN_NAME}/compte/vues
```

- [ ] **Step 2:** `uv run pytest tests/alertes/test_rendu.py -v` → FAIL.
- [ ] **Step 3: Implement.**
  - Libellés par `jeu.cle` : attributions « nouvelle/nouvelles attribution(s) »,
    « modifiée(s) » ; AO « nouvel/nouveaux appel(s) d'offres », « modifié(s) ».
    Titres de tableaux : « Nouvelles attributions » / « Attributions
    modifiées », « Nouveaux appels d'offres » / « Appels d'offres modifiés ».
  - Introduction : « La vue [X](lien) a détecté » + même déclinaison que l'objet.
  - Préparation des lignes : `format_values` (montants), dates `strftime("%d/%m")`,
    puis dicts de cellules déjà prêtes (texte + URL éventuelle) communs aux
    deux gabarits. Objet + lot : `objet`, puis ` — lot {lotId} : {lotIntitule}`
    selon les champs présents.
  - Deux `jinja2.Environment(loader=FileSystemLoader(<dossier templates>))` :
    `autoescape=True` pour le HTML, `False` pour le markdown, avec un filtre
    `md` qui échappe `|` (et les retours à la ligne) dans les cellules.
  - Colonnes et en-têtes : tableaux de la spec, section « Rendu ».
  - Pied : « Vous recevez cet email car vous avez activé une alerte sur la vue
    X. [Gérer mes alertes](https://{DOMAIN_NAME}/compte/vues) ».
- [ ] **Step 4:** même commande → PASS.
- [ ] **Step 5: Commit** `Alertes : rendu HTML et markdown (#100)`.

### Task 5: Exécution des alertes du jour

**Files:**

- Create: `src/alertes/execution.py`
- Test: `tests/alertes/test_execution.py`

**Interfaces:**

- Consumes: `list_alertes`, `set_repere` (tâche 2) ; `est_due`, `repere_actuel`, `selectionner`, `VueIllisible` (tâche 3) ; `rendre_alerte` (tâche 4) ; `send_html` (tâche 1).
- Produces:

  - `@dataclass class Rapport: envoyees: list[int]; ignorees: list[int]; echecs: list[tuple[int, str]]` (ids de vues ; message d'erreur).
  - `executer_alertes(jour: date, envoyer: Callable[[str, str, str, str], None] = send_html) -> Rapport`.
  - `_a_acces(user_id: int) -> bool` = `TOUS_ABONNES or has_access(user_id)` (point de substitution des tests).

- [ ] **Step 1: Write the failing tests.** Fixtures : `users_db_path`
      (copier celle de `tests/saved_views/conftest.py` dans
      `tests/alertes/conftest.py`), `con_alertes`, un faux `envoyer` qui
      enregistre ses appels, `monkeypatch.setattr(execution, "_a_acces", ...)`.
      Utilisateur vérifié via `auth_db.set_email_verified(uid)`.

```python
def test_envoie_et_avance_le_repere(...):
    # alerte quotidienne, repère R0 ; jour = vendredi 2026-12-04
    rapport = executer_alertes(date(2026, 12, 4), envoyer=faux)
    assert rapport.envoyees == [view_id] and len(faux.appels) == 1
    assert faux.appels[0][0] == "v@ex.fr"
    assert get(view_id, uid)["alerte_repere"] == repere_actuel(ATTRIBUTIONS)

def test_hebdomadaire_seulement_le_lundi(...):
    assert executer_alertes(date(2026, 12, 8), envoyer=faux).envoyees == []
    assert executer_alertes(date(2026, 12, 7), envoyer=faux).envoyees == [view_id]

def test_ignore_sans_acces_ou_email_non_verifie(...):
    # repère inchangé, aucun envoi, id dans rapport.ignorees

def test_echec_envoi_garde_le_repere(...):
    # envoyer lève RuntimeError -> rapport.echecs == [(view_id, "…")],
    # repère toujours R0 ; une seconde vue est quand même envoyée

def test_rien_de_nouveau_pas_d_email_mais_repere_avance(...):
    # vue filtrée sans résultat dans la fenêtre : aucun envoi, repère = R

def test_repere_a_jour_aucune_requete(...):
    # alerte_repere == repere_actuel -> ni envoi ni échec

def test_repere_nul_pose_le_repere_sans_envoyer(...):
    # Review Focus 2

def test_vue_illisible_ignoree_pas_en_echec(...):
    # query "objet=ancien" -> rapport.ignorees, rapport.echecs == []  (Review Focus 1)
```

- [ ] **Step 2:** `uv run pytest tests/alertes/test_execution.py -v` → FAIL.
- [ ] **Step 3: Implement `executer_alertes`.**
  - `R` par jeu, mis en cache dans la boucle (`dict` indexé par `jeu.cle`).
  - Ordre par alerte : `est_due` → jeu connu → `email_verified` et
    `_a_acces` → repère nul (poser `R`, continuer) → `R <= repère`
    (continuer) → `selectionner` → rien : `set_repere(R)` ; sinon
    `rendre_alerte`, `envoyer`, puis `set_repere(R)`.
  - `VueIllisible` et `table_name` inconnu → `ignorees` + `logger.warning` ;
    toute autre exception → `echecs` + `logger.exception`, repère inchangé.
- [ ] **Step 4:** même commande → PASS.
- [ ] **Step 5: Commit** `Alertes : exécution quotidienne (#100)`.

### Task 6: Activation dans `/compte/vues`

**Files:**

- Create: `src/alertes/activation.py`
- Modify: `src/saved_views/ui.py` (`_view_row`), `src/pages/compte/vues.py`
- Test: `tests/alertes/test_activation.py`, `tests/saved_views/test_ui.py`

**Interfaces:**

- Consumes: `set_alerte`, `get` (tâche 2) ; `repere_actuel` (tâche 3) ; `jeu_depuis_table_vues`.
- Produces: `changer_alerte(view_id: int, user_id: int, frequence: str | None) -> None`.

- [ ] **Step 1: Write the failing tests** (`repere_actuel` remplacé par
      `monkeypatch.setattr(activation, "repere_actuel", lambda jeu: valeur)`)

```python
def test_activation_pose_le_repere(...):
    changer_alerte(view_id, uid, "quotidienne")          # repere_actuel -> R1
    assert (row["alerte_frequence"], row["alerte_repere"]) == ("quotidienne", R1)

def test_changement_de_frequence_garde_le_repere(...):
    changer_alerte(view_id, uid, "quotidienne")          # R1
    changer_alerte(view_id, uid, "hebdomadaire")         # repere_actuel -> R2
    assert row["alerte_repere"] == R1

def test_desactivation_puis_reactivation(...):
    changer_alerte(view_id, uid, None)
    assert row["alerte_frequence"] is None and row["alerte_repere"] is None
    changer_alerte(view_id, uid, "quotidienne")          # repere_actuel -> R2
    assert row["alerte_repere"] == R2                     # Review Focus 5

def test_vue_d_un_autre_inchangee(...):
    changer_alerte(view_id, autre_uid, "quotidienne")
    assert get(view_id, uid)["alerte_frequence"] is None
```

Dans `tests/saved_views/test_ui.py` : `str(_view_row(vue))` contient
`Alerte`, `Quotidienne`, `Chaque lundi` sans alerte ; `🔔 Quotidienne`,
`Chaque lundi`, `Désactiver` (et pas l'item `Quotidienne`) si
`alerte_frequence == "quotidienne"` ; symétrique pour `hebdomadaire`.

- [ ] **Step 2:** `uv run pytest tests/alertes/test_activation.py tests/saved_views/test_ui.py -v` → FAIL.
- [ ] **Step 3: Implement.**
  - `changer_alerte` : vue introuvable pour cet utilisateur → rien ;
    `None` → `set_alerte(..., None, None)` ; activation depuis `NULL` →
    `repere_actuel(jeu)` ; changement → repère conservé.
  - `_view_row` : `dbc.DropdownMenu` (libellé selon le tableau de la spec,
    `size="sm"`, `color="secondary"`, `outline`-style cohérent avec les
    boutons voisins), items
    `id={"type": "vue-alerte", "index": view_id, "frequence": "quotidienne" | "hebdomadaire" | "aucune"}`.
  - `vues.py` : callback `choisir_alerte` sur
    `Input({"type": "vue-alerte", "index": ALL, "frequence": ALL}, "n_clicks")`,
    `Output("vues-list", "children", allow_duplicate=True)`,
    `prevent_initial_call=True` ; garde `if not ctx.triggered_id or not any(n_clicks)` ;
    `"aucune"` → `None` ; puis `_views_list(current_user.id)`.
  - Phrase sous la liste dans `_content()` : « Les alertes sont envoyées à 8 h
    à {current_user.email} : chaque jour ouvré, ou chaque lundi. »
- [ ] **Step 4:** même commande → PASS, puis
      `uv run pytest tests/saved_views -v` → PASS.
- [ ] **Step 5: Vérification visuelle.** `uv run run.py`, se connecter avec un
      compte abonné ayant une vue, ouvrir `/compte/vues` : activer, changer,
      désactiver ; le libellé suit, la liste se réaffiche. Capture d'écran.
- [ ] **Step 6: Commit** `Vues : menu d'alerte dans /compte/vues (#100)`.

### Task 7: Flow et déploiement Prefect

**Files:**

- Modify: `pyproject.toml`, `.template.env`, `.github/workflows/deploy.yaml`, `CLAUDE.md`
- Create: `src/alertes/flow.py`, `src/alertes/deployment.py`, `deploy/colibre-prefect-worker.service`

**Interfaces:**

- Consumes: `executer_alertes`, `Rapport` (tâche 5) ; `init_mailer`.
- Produces: flow `alertes_vues(jour: date | None = None)`, entrypoint `src/alertes/flow.py:alertes_vues`.

- [ ] **Step 1: Dépendance.** `pyproject.toml` :
      `[project.optional-dependencies] alertes = ["prefect>=3.9,<4"]` ;
      `uv lock` ; vérifier `uv run python -c "import prefect"` → ImportError (pas
      dans l'env par défaut) et `uv run --extra alertes python -c "import prefect"` → OK.
- [ ] **Step 2: `flow.py`.** En tête de module : `load_dotenv()` **avant** tout
      import `src.*` ; imports `src.*` dans le corps du flow. Corps :
      `jour = jour or datetime.now(ZoneInfo("Europe/Paris")).date()` ;
      `init_mailer()` ; `rapport = executer_alertes(jour)` ; journaliser les
      compteurs et chaque échec via `get_run_logger()` ; si `rapport.echecs` :
      `raise RuntimeError(f"{len(rapport.echecs)} alerte(s) en échec")`.
- [ ] **Step 3: `deployment.py`** (n'importe aucun module `src.*`) :
      `RACINE = Path(__file__).resolve().parents[2]` ; créer le workpool s'il
      manque (`get_client(sync_client=True)`, `read_work_pool("colibre")`,
      `ObjectNotFound` → `create_work_pool(WorkPoolCreate(name="colibre", type="process"))`) ;
      `flow.from_source(source=str(RACINE), entrypoint="src/alertes/flow.py:alertes_vues").deploy(name="colibre-alertes-vues", work_pool_name="colibre", schedules=[Cron("0 8 * * 1-5", timezone="Europe/Paris")])`.
- [ ] **Step 4: Smoke test local** (serveur Prefect éphémère, envois en sandbox) :
      `PREFECT_API_URL= MAIL_SUPPRESS_SEND=true uv run --extra alertes python -c "from datetime import date; from src.alertes.flow import alertes_vues; alertes_vues(jour=date(2026, 12, 7))"`
      → état `Completed`, compteurs journalisés.
- [ ] **Step 5: Exploitation.**
  - `deploy/colibre-prefect-worker.service` : `User=colibre`,
    `WorkingDirectory=/var/www/colibre`, `EnvironmentFile=/var/www/colibre/.env`,
    `ExecStart=/var/www/colibre/.venv/bin/prefect worker start --pool colibre --type process`,
    `Restart=always`, `WantedBy=multi-user.target`.
  - `.template.env` : `PREFECT_API_URL=` et `PREFECT_API_AUTH_STRING=` avec
    un commentaire (worker des alertes, prod seulement).
  - `deploy.yaml` : `pip install '.[alertes]'`.
  - `CLAUDE.md` : section « Alertes des vues » sous Deployment :
    installation du service (cp, daemon-reload, enable --now), commande de
    déploiement `uv run --extra alertes src/alertes/deployment.py`, seule la
    prod a un worker, le worker n'a pas à être redémarré après un
    déploiement de l'app.
- [ ] **Step 6: Suite complète.** `uv run pytest -q` → seul l'échec de
      référence (`test_prompt_tips_mentions_columns_and_examples`).
- [ ] **Step 7: Commit** `Alertes : flow et déploiement Prefect (#100)`.
