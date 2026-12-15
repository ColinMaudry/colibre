# Mes factures — factures Frisbii dans l'espace compte (#155)

- **Issue** : [#155](https://github.com/ColinMaudry/decp.info/issues/155)
- **Date** : 2026-12-15

## Objectif et pourquoi

Les abonné·es ne reçoivent pas les emails Frisbii contenant leurs factures.
L'issue demande qu'ils puissent retrouver leurs factures dans leur compte :
une section « Mes factures » dans `/compte/abonnement`, tableau trié par ordre
anti-chronologique (date de facturation, montant HT, lien de téléchargement), et
un bouton pour télécharger les 12 dernières factures.

La délivrabilité des emails Frisbii elle-même est **hors périmètre** (décision
du porteur de l'issue, 2026-12-15).

## Comportement validé contre l'API Frisbii réelle (clé API du projet, 2026-12-15)

- `GET /v1/list/invoice?customer={handle}&from=2020-01-01&size=100` renvoie
  `{"content": [...], "count": N, "range": "created"}`. La liste est **déjà
  triée par `created` décroissant** (ordre anti-chronologique natif). `size`
  max = 100 ; au-delà, paginer en déplaçant `to` sur le `created` du dernier
  élément reçu. **Customer inexistant ou sans facture → HTTP 200, `count: 0`,
  `content: []`** (vérifié avec un handle inconnu : aucun 404, donc aucun
  mapping d'erreur vers liste vide — seules les vraies erreurs API réseau /
  5xx / 401 lèvent `FrisbiiError`). Un compte Frisbii réel compte 40 factures,
  avec les états `settled`, `failed` et `cancelled`.
- `GET /v1/invoice/{handle}` sur un handle inconnu → **404** « Invoice not
  found » : la route proxy de téléchargement renvoie 404 dans ce cas (facture
  inexistante ou n'appartenant pas à l'utilisateur).
- Champs retenus : `handle`, `number`, `state`, `created`, `amount_ex_vat`
  (centimes, ex. 5000 = 50,00 € HT), `currency`, `download_url`.
- `GET /v1/invoice/{handle}/pdf` renvoie **404** : ne pas utiliser. Le PDF se
  récupère en suivant le champ `download_url` de la facture
  (`https://pdf-api.reepay.com/v1/invoice/{id}`) **avec l'auth Basic serveur**
  → 200 `application/pdf` + `content-disposition: attachment; filename="IN-2026-00041.pdf"`. Les factures `cancelled` n'ont pas de
  `download_url` ; les `failed` si.

## Décisions clés

1. **Source live, pas de cache en base.** À chaque chargement de
   `/compte/abonnement`, appel `list_invoices(customer_handle)` avec un
   **timeout dédié de 5 s** (le `_TIMEOUT` partagé de 15 s rendrait toute la
   page compte lente pendant une panne Frisbii ; 5 s reste imperceptible en
   fonctionnement normal). Frisbii reste la source de vérité ; aucune table,
   aucune migration, aucun webhook `invoice.*`. Une erreur API ne casse pas la
   page : la section affiche un message discret à la place du contenu.
2. **Proxy serveur obligatoire pour les téléchargements.** Le PDF exige
   l'auth Basic de la clé privée : on ne redirige jamais le navigateur vers
   `download_url`. Deux routes Flask, toutes deux `login_required` et
   vérifiant l'appartenance de la facture au customer de l'utilisateur
   connecté (`GET /v1/invoice/{handle}` → `invoice["customer"] == handles.customer_handle(current_user.id)`) :
   - `GET /subscriptions/factures/<handle>/pdf` : stream le PDF avec le
     `content-disposition` de Frisbii (`IN-2026-00041.pdf`). 404 si la facture
     n'existe pas ou n'appartient pas à l'utilisateur.
   - `GET /subscriptions/factures/zip` : les **12 dernières factures
     téléchargeables** (celles ayant un `download_url` — une facture `cancelled`
     n'en a pas et est sautée), chaque PDF téléchargé puis agrégé en mémoire
     (`zipfile`), réponse `application/zip` nommée `factures_colibre.zip`.
     Si un téléchargement individuel échoue, on **saute ce fichier et on
     continue** (log warning) : le ZIP contient ce qui a pu être récupéré,
     plutôt que d'échouer globalement. Les fichiers séparés dans un dossier au
     choix de l'utilisateur sont impossibles côté navigateur → ZIP (choix
     acté dans l'issue).
3. **Section toujours visible, en-têtes compris.** « Mes factures » s'affiche
   pour tout utilisateur connecté sur `/compte/abonnement`, même sans aucune
   facture : en-têtes de colonnes visibles + ligne « Aucune facture pour le
   moment. » (décision du porteur, 2026-12-15 : l'utilisateur repère où seront
   les factures).

## Interface `/compte/abonnement`

Section « Mes factures » ajoutée dans `src/pages/compte/abonnement.py`, sous
le bloc de statut d'abonnement :

- Titre `H3` « Mes factures » + bouton à droite « Télécharger les 12 dernières
  factures (ZIP) » (désactivé quand il n'y a aucune facture).
- Tableau (`dbc.Table`) : **Date** (`created`, format date français) |
  **Montant HT** (`amount_ex_vat / 100`, ex. « 50,00 € HT ») | **Statut**
  (discret : « Payée » ou rien pour `settled` ; « Paiement échoué » pour
  `failed` ; « Annulée » pour `cancelled`) | **PDF** (lien « Télécharger »
  vers `/subscriptions/factures/<handle>/pdf` quand `download_url` est
  présent, sinon « — »).
- Sans facture : en-têtes + « Aucune facture pour le moment. » Bouton ZIP
  désactivé.
- Erreur Frisbii (réseau, clé, 5xx) : en-têtes + « Les factures ne sont pas
  disponibles pour le moment. » (log côté serveur), jamais de 500.

## Architecture

| Fichier                          | Changement                                                                                                                                                                                        |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/subscriptions/client.py`    | `list_invoices(customer_handle)` (pagination `size=100` par boucle sur `to`) ; `get_invoice(handle)` ; `download_invoice_pdf(download_url)` → bytes + filename (lu dans le `content-disposition`) |
| `src/subscriptions/routes.py`    | Routes `/subscriptions/factures/<handle>/pdf` et `/subscriptions/factures/zip`, `login_required`, vérification d'appartenance via `handles.customer_handle`                                       |
| `src/pages/compte/abonnement.py` | Section « Mes factures » (titre + bouton ZIP + tableau), appelée dans `layout()` pour tout utilisateur connecté                                                                                   |

Pas de changement de schéma SQLite, pas de webhook, pas de nouvelle page de
navigation.

## Tests

- Tests unitaires du client (mock `httpx`) : liste + pagination, champs mappés,
  erreur API → `FrisbiiError`.
- Tests des routes Flask (client de test Flask, utilisateur loggé, client
  Frisbii mocké) : PDF servi uniquement pour une facture du propre customer
  (404/403 sinon), ZIP contient les 12 dernières factures nommées
  `IN-2026-*.pdf`.
- Test de la page : section « Mes factures » présente avec en-têtes même sans
  facture (mock `list_invoices` → `[]`).

## Hors périmètre

- Délivrabilité des emails de factures envoyés par Frisbii.
- Historique des factures au-delà de ce que l'API renvoie (la liste couvre
  tout l'historique via `from=2020-01-01` + pagination).
- Page dédiée dans la navigation de l'espace compte (la section suffit).
