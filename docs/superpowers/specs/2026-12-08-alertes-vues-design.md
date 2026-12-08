# Alertes email sur les vues sauvegardées (#100)

## Objectif

Un abonné active, depuis `/compte/vues`, une alerte quotidienne (jours ouvrés)
ou hebdomadaire (lundi) sur une vue sauvegardée, d'attributions ou d'appels
d'offres. Chaque matin, un flow Prefect envoie par Brevo, pour chaque alerte
due, un email listant les lignes de la vue nouvelles ou modifiées depuis le
dernier envoi. Aucun email quand il n'y a rien.

## Écarts avec l'issue

| Issue                                                                   | Retenu                                                                                              | Raison                                                                                                                       |
| ----------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Workpool `local`, déploiement depuis GitHub                             | Workpool Process `colibre`, code lu depuis le dossier de l'app (`from_source` local)                | Colibre changera de serveur ; le worker la suit. Le flow tourne toujours sur la version déployée de l'app                    |
| `PREFECT_API_PASSWORD`                                                  | `PREFECT_API_AUTH_STRING`                                                                           | Nom utilisé par Prefect et par decp-processing                                                                               |
| Repère = date-heure du lancement du flow, plus stockage des uid envoyés | Repère = max des horodatages présents dans les données au moment de l'envoi ; pas de stockage d'uid | Un traitement decp-processing qui horodate avant 8 h mais publie après 8 h ferait perdre ses lignes avec un repère d'horloge |
| Titulaire suivi de `(acheteur_departement)`                             | `(titulaire_departement_code)`                                                                      | Coquille                                                                                                                     |
| Acheteur suivi du département                                           | Lieu d'exécution s'il existe, sinon département de l'acheteur                                       | Demande en revue de design                                                                                                   |
| Objet « [n] nouvelles … publiés »                                       | Objet selon le cas (nouveaux, modifiés, les deux), accordé                                          | L'issue ne couvrait pas le cas « modifications seules »                                                                      |
| Une ligne par enregistrement                                            | Attributions : une ligne par marché, titulaires regroupés                                           | Lisibilité de l'email                                                                                                        |

`ajoute_le` et `modification_ajoutee_le` (date-time UTC) sont déjà publiés par
decp-processing dans les deux jeux de données ; `modification_ajoutee_le` est
nul pour la première version connue.

## Données

Migration `0018_alertes_vues` dans `src/migrations.py`, colonnes ajoutées à
`saved_views` (et au `SCHEMA` de `src/saved_views/db.py` pour les bases
fraîches) :

- `alerte_frequence TEXT` : `NULL`, `'quotidienne'` ou `'hebdomadaire'` ;
- `alerte_repere TEXT` : datetime ISO UTC, `NULL` si pas d'alerte.

L'écrasement d'une vue (`upsert`, `ON CONFLICT … DO UPDATE SET query, updated_at`) conserve ces colonnes. La suppression d'une vue supprime son
alerte.

`repere_actuel(jeu) -> datetime | None` : plus grand des horodatages
`ajoute_le` et `modification_ajoutee_le` de la table DuckDB du jeu, en
ignorant les `NULL` (vérifier le comportement de `greatest` dans DuckDB ;
sinon `max` séparés puis maximum Python).

## Interface `/compte/vues`

Dans `_view_row` (`src/saved_views/ui.py`), un `dbc.DropdownMenu` par vue :

| État         | Libellé           | Choix                     |
| ------------ | ----------------- | ------------------------- |
| sans alerte  | `Alerte`          | Quotidienne, Chaque lundi |
| quotidienne  | `🔔 Quotidienne`  | Chaque lundi, Désactiver  |
| hebdomadaire | `🔔 Chaque lundi` | Quotidienne, Désactiver   |

- Un clic enregistre immédiatement ; le libellé fait office de confirmation.
- Ids des choix : `{"type": "vue-alerte", "index": view_id, "frequence": "quotidienne" | "hebdomadaire" | "aucune"}`. Un callback `ALL` lit
  `ctx.triggered_id`, écrit, puis réaffiche la liste (même schéma que
  `vue-delete`).
- `saved_views.db.set_alerte(view_id, user_id, frequence, repere)` filtre sur
  `user_id`.
  - activation (aucune → fréquence) : `alerte_repere = repere_actuel(jeu)` ;
  - changement de fréquence : repère inchangé ;
  - désactivation : fréquence et repère à `NULL`.
- Phrase sous la liste : « Les alertes sont envoyées à 8 h à <email> : chaque
  jour ouvré, ou chaque lundi. »

## Sélection (`src/alertes/selection.py`)

Fonctions pures, sans Prefect ni Dash.

1. Alertes dues : `quotidienne` à chaque passage, `hebdomadaire` si la date
   (Europe/Paris) est un lundi. Requête unique :
   `saved_views JOIN users` où `alerte_frequence IS NOT NULL`, avec `email`
   et `email_verified`.
2. Ignorée (repère inchangé) si `email_verified` est faux ou si
   `TOUS_ABONNES or has_access(user_id)` est faux.
3. `R = repere_actuel(jeu)`, calculé une fois par jeu et par passage. Si
   `R <= alerte_repere`, rien à faire.
4. Filtre de la vue : `jeu_depuis_table_vues(table_name)`,
   `ast_from_dict(json.loads(query)["ast"])`,
   `ast_to_sql(ast, jeu.schema, operateurs=True)`.
5. Deux sélections, ajoutées au `WHERE` de la vue :
   - nouveaux : `ajoute_le > repère AND ajoute_le <= R` ;
   - modifiés : `modification_ajoutee_le > repère AND modification_ajoutee_le <= R AND ajoute_le <= repère`.
6. Pour chacune :
   - nombre : `jeu.sql_compte_unique` (marchés distincts pour les
     attributions, avis distincts pour les AO) ;
   - lignes : tri `jeu.tri_defaut`, `LIMIT 30` ;
     - attributions : `GROUP BY uid`, `any_value` pour `objet`,
       `acheteur_id`, `acheteur_nom`, `acheteur_departement_code`,
       `lieuExecution_code`, `montant_rationalise`, `dateNotification` ;
       liste des titulaires (`titulaire_id`, `titulaire_nom`,
       `titulaire_departement_code`) triée par nom ;
     - AO : une ligne par `uid` (lot) : `urlAvis`, `objet`, `lotId`,
       `lotIntitule`, `acheteur_id`, `acheteur_nom`,
       `acheteur_departement_code`, `lieuExecution_code`, `codeCPV`,
       `dateLimiteReponse`, `montantEstime`.
7. Retourne les deux sélections (nombre, lignes) et `R`.

## Rendu (`src/alertes/rendu.py`, `src/alertes/templates/`)

`rendre_alerte(vue, jeu, nouveaux, modifies) -> (objet, html, texte)`, pure.
Un contexte commun, déjà formaté, alimente deux gabarits Jinja2 :

- `alerte.html.j2` : échappement automatique, styles en ligne ;
- `alerte.md.j2` : markdown envoyé en version texte ; `|` échappés dans les
  cellules.

Contenu :

- Objet, selon le cas (accords via `src/utils/pluriel.accorder`) :
  - « 3 nouvelles attributions pour la vue X » ;
  - « 2 attributions modifiées pour la vue X » ;
  - « 3 nouvelles attributions et 2 modifiées pour la vue X » ;
  - AO : « nouveaux appels d'offres », « modifiés ».
- Introduction : « La vue [X](lien) a détecté … », même déclinaison.
- Tableau « Nouveaux … », puis tableau « … modifiés », chacun omis s'il est
  vide ; sous un tableau de 30 lignes : « Voir toutes les données de la vue
  [X](lien) ».
- Pied : « Vous recevez cet email car vous avez activé une alerte sur la vue
  X. [Gérer mes alertes](APP_BASE_URL/compte/vues) ».

URLs absolues sur `APP_BASE_URL` ; lien de vue par `build_view_url(name, token)`.

Colonnes attributions :

| Lien                  | Objet   | Acheteur (lieu) | Titulaires (dép.)                                                                     | Montant               | Notification |
| --------------------- | ------- | --------------- | ------------------------------------------------------------------------------------- | --------------------- | ------------ |
| `/attributions/<uid>` | `objet` | voir ci-dessous | 3 premiers, lien `/titulaires/<id>`, `(titulaire_departement_code)`, puis `+N autres` | `montant_rationalise` | `dd/MM`      |

Colonnes AO :

| Avis      | Objet + lot                                                              | Acheteur (lieu) | Code CPV  | Date limite | Montant estimé  |
| --------- | ------------------------------------------------------------------------ | --------------- | --------- | ----------- | --------------- |
| `urlAvis` | `objet`, puis ` — lot {lotId} : {lotIntitule}` selon les champs présents | voir ci-dessous | `codeCPV` | `dd/MM`     | `montantEstime` |

Cellule acheteur : nom avec lien `/acheteurs/<id>` (pas de lien si l'id est
nul), suivi de `(lieu d'exécution : <lieuExecution_code>)` si renseigné,
sinon `(<acheteur_departement_code>)`.

Montants au format `1 234,56 €` via le formateur existant (à localiser, pas
de second formateur).

## Envoi (`src/auth/mailer.py`)

`send_html(to, subject, html, text)` : `send_transac_email(subject=…, html_content=…, text_content=…, sender=_sender(), to=[{"email": to}])`, même
mode sandbox que `_send_template` (`X-Sib-Sandbox: drop` si
`MAIL_SUPPRESS_SEND` ou `DEVELOPMENT`). Lève en cas d'échec.

## Flow (`src/alertes/flow.py`)

- `@flow alertes_vues(date: date | None = None)` ; défaut : date du jour à
  Paris. Le paramètre permet de forcer un lundi depuis l'UI Prefect.
- Démarrage : `load_dotenv()` (dossier de travail = racine de l'app),
  `init_mailer()`, import de `src.db` (DuckDB en lecture seule).
- `@task traiter_vue(vue)` : sélection, rendu, `send_html`, puis
  `UPDATE saved_views SET alerte_repere = R WHERE id = ?`, seulement après
  envoi réussi.

Erreurs :

- échec d'une vue (filtre, Brevo…) : journalisé avec l'id de la vue, repère
  inchangé, les autres vues continuent ; retenté au passage suivant ;
- au moins un échec : le flow finit `Failed` (visible dans Prefect) ;
- vue supprimée ou alerte désactivée entretemps : `UPDATE` sans effet.

## Déploiement

- `prefect` dans un extra `[project.optional-dependencies] alertes` ; l'app
  web ne l'importe pas. Extra plutôt que groupe uv : la prod installe par
  `pip install .` (`.github/workflows/deploy.yaml`), qui ignore les groupes.
- `src/alertes/deployment.py`, lancé par
  `uv run --extra alertes src/alertes/deployment.py` :
  - crée le workpool Process `colibre` s'il n'existe pas ;
  - `flow.from_source(source=<racine du dépôt déduite de __file__>, entrypoint="src/alertes/flow.py:alertes_vues").deploy( name="colibre-alertes-vues", work_pool_name="colibre", schedules=[Cron("0 8 * * 1-5", timezone="Europe/Paris")])`.
- `deploy/colibre-prefect-worker.service` : `.venv/bin/prefect worker start --pool colibre`, `User=colibre` (même utilisateur que l'app, qui écrit
  `users.sqlite`), `WorkingDirectory=/var/www/colibre`,
  `EnvironmentFile=/var/www/colibre/.env`.
- `.template.env` : `PREFECT_API_URL`, `PREFECT_API_AUTH_STRING`.
- CLAUDE.md : installation initiale du worker (comme la sauvegarde).
- `deploy.yaml` : `pip install .[alertes]` au lieu de `pip install .`. Le
  worker n'a pas à être redémarré après un déploiement : chaque passage lance
  un nouveau processus qui lit le code sur le disque.
- Seule l'instance de prod a un worker ; test.colibre.fr n'envoie pas
  d'alertes.

## Tests

pytest, sans navigateur ; Prefect et Brevo remplacés par des doublures.

- Fixtures (`tests/conftest.py`) : `ajoute_le`, `modification_ajoutee_le`,
  `lieuExecution_code` ; lignes nouvelles, modifiées, antérieures au repère ;
  une attribution à plusieurs titulaires.
- `selection` : bornes `]repère, R]`, répartition nouveaux/modifiés, `R`
  retourné, regroupement par `uid`, limite 30, filtre de la vue appliqué.
- `rendu` : trois variantes d'objet et accords, lieu d'exécution ou
  département, pas de lien si id nul, lien « Voir toutes les données »
  seulement à 30 lignes, `|` échappés en markdown.
- Flow (`.fn`, faux `send_html`) : hebdomadaire seulement le lundi, pas
  d'envoi sans accès ou email non vérifié, repère inchangé si l'envoi échoue
  et avancé s'il réussit, pas d'email si rien de nouveau.
- `/compte/vues` (callback appelé directement) : repère initialisé à
  l'activation, conservé au changement de fréquence, remis à `NULL` à la
  désactivation ; impossible de modifier la vue d'un autre utilisateur.

## Hors périmètre

- Remise à zéro du repère au retour d'un abonné : le premier email couvre la
  période d'absence, borné à 30 lignes par tableau.
- Lien de désabonnement en un clic (`List-Unsubscribe`) : le pied renvoie vers
  `/compte/vues`.
- Relance automatique dans le même passage.
