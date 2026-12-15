# Mes factures — plan d'implémentation (#155)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Afficher les factures Frisbii d'un abonné dans une section « Mes factures » de `/compte/abonnement` (tableau date / montant HT / statut / lien PDF), avec téléchargement individuel et un ZIP des 12 dernières factures, le tout en live depuis l'API Frisbii via un proxy serveur authentifié.

**Architecture:** Nouvelles fonctions dans le client HTTP Frisbii (`list_invoices`, `get_invoice`, `download_invoice_pdf`), deux routes Flask proxy protégées (`/subscriptions/factures/<handle>/pdf`, `/subscriptions/factures/zip`) avec vérification d'appartenance au customer de l'utilisateur, et une section rendue dans `layout()` de la page compte abonnement. Pas de cache en base, pas de migration.

**Tech Stack:** Python, Flask (blueprint `subscriptions_bp`), Dash + dash-bootstrap-components (page), httpx (client API), zipfile (ZIP en mémoire), pytest (fixtures `fake_httpx`, `logged_in_client` dans `tests/subscriptions/conftest.py`).

**Spec:** `docs/superpowers/specs/2026-12-15-issue-155-mes-factures-design.md`

## Global Constraints

- Source live uniquement : appel API à chaque chargement de page, aucune table SQLite, aucune migration, aucun webhook `invoice.*`.
- Le PDF ne passe jamais par le navigateur directement (`download_url` exige l'auth Basic) : uniquement via les routes proxy, qui vérifient `invoice["customer"] == handles.customer_handle(current_user.id)`.
- Section « Mes factures » toujours rendue pour tout utilisateur connecté, en-têtes de colonnes compris, même sans aucune facture (« Aucune facture pour le moment. »).
- Timeout dédié de 5 s pour l'appel liste (pas le `_TIMEOUT` de 15 s) ; erreur API → message discret dans la section, jamais de 500.
- Libellés UI en français. Montant HT affiché avec centimes et virgule : « 50,00 € HT ». Date de facturation affichée avec l'année, sans l'heure : « 07/12/2026 ».
- Routes exactes : `GET /subscriptions/factures/<handle>/pdf` et `GET /subscriptions/factures/zip` (GET, donc pas de CSRF). Archive ZIP nommée `factures_colibre.zip`, fichiers nommés d'après le `content-disposition` de Frisbii (`IN-2026-00041.pdf`).

## Review Focus

1. Utilisateur connecté sans customer Frisbii (essai, jamais souscrit) : `list_invoice` renvoie `count: 0` (HTTP 200, vérifié) → section avec en-têtes + « Aucune facture pour le moment. » → test `test_section_visible_avec_entetes_sans_factures` (Task 3).
2. Facture appartenant à un autre customer : route PDF → 404 → test `test_invoice_pdf_autre_customer_404` (Task 2).
3. Panne Frisbii au chargement de la page : section affiche « Les factures ne sont pas disponibles pour le moment. », page sinon intacte → test `test_section_erreur_api_message_discret` (Task 3).
4. ZIP : les 12 dernières factures **téléchargeables** (`download_url` présent ; les `cancelled` sont sautées), échec individuel d'un PDF → fichier sauté, ZIP partiel servi → tests `test_zip_...` (Task 2).
5. Plus de 100 factures : pagination par boucle sur `to` → test `test_list_invoices_pagine_au_dela_de_100` (Task 1).

---

### Task 1: Client Frisbii — fonctions invoices

**Files:**

- Modify: `src/subscriptions/client.py`
- Test: `tests/subscriptions/test_client.py`

**Interfaces:**

- Consumes: `_call(method, path, json, base_url, params)` existant ; `httpx.request` (mocké par la fixture `fake_httpx`).
- Produces:

  - `list_invoices(customer_handle: str) -> list[dict]` — `GET /v1/list/invoice` avec `params={"customer": handle, "from": "2020-01-01", "size": 100}`, timeout 5 s (`_LIST_TIMEOUT = 5.0`) ; boucle de pagination : tant que `len(content) < count` et dernière page non vide, rappeler avec `to` = `created` du dernier élément ; retourne la liste complète (déjà triée par `created` décroissant côté API).
  - `get_invoice(handle: str) -> dict` — `GET /v1/invoice/{handle}` ; 404 → `FrisbiiError(404, ...)` (déjà le comportement de `_call`).
  - `download_invoice_pdf(download_url: str) -> tuple[bytes, str]` — GET sur l'URL absolue avec auth Basic, retourne `(resp.content, filename)` ; `filename` extrait du header `content-disposition` (`filename="..."`), fallback `"facture.pdf"`. Passe par `httpx.request` (mockable) mais lit `.content`/`.headers`, pas `.json()`.

- [ ] **Step 1: Write the failing tests** in `tests/subscriptions/test_client.py` (style existant, fixture `fake_httpx`) :
  - `test_list_invoices_appelle_l_api_avec_customer_et_from` : queue une `Response(200, {"content": [...], "count": 1, "range": "created"})` ; assert `params == {"customer": "colibre-1", "from": "2020-01-01", "size": 100}` et retour == content.
  - `test_list_invoices_pagine_au_dela_de_100` : première réponse `count: 150` avec 100 éléments, deuxième `count: 150` avec 50 ; assert 2 appels, le second avec `to` = `created` du 100e élément ; retour de 150 éléments.
  - `test_list_invoices_customer_inconnu_retourne_liste_vide` : `Response(200, {"content": [], "count": 0})` → `[]`, un seul appel.
  - `test_get_invoice_404_leve_frisbii_error` : `Response(404, {...})` → `pytest.raises(client.FrisbiiError)` avec `status_code == 404`.
  - `test_download_invoice_pdf_retourne_bytes_et_filename` : réponse ad hoc avec `.content = b"%PDF-..."` et `.headers = {"content-disposition": 'attachment; filename="IN-2026-00041.pdf"'}` → `(b"%PDF-...", "IN-2026-00041.pdf")` ; assert l'appel est fait sur l'URL absolue fournie avec `auth=("priv_test", "")`.
- [ ] **Step 2: Run to verify they fail**

  Run: `uv run pytest tests/subscriptions/test_client.py -k "invoice" -v`
  Expected: FAIL (AttributeError / function not defined).

- [ ] **Step 3: Implement** `list_invoices`, `get_invoice`, `download_invoice_pdf` + `_LIST_TIMEOUT` in `src/subscriptions/client.py` (signatures ci-dessus ; pagination en boucle sur `to`).
- [ ] **Step 4: Run to verify they pass**

  Run: `uv run pytest tests/subscriptions/test_client.py -v`
  Expected: all PASS.

- [ ] **Step 5: Commit**

  ```bash
  git add src/subscriptions/client.py tests/subscriptions/test_client.py
  git commit -m "feat(#155): client Frisbii - list/get invoices et téléchargement PDF"
  ```

### Task 2: Routes proxy de téléchargement

**Files:**

- Modify: `src/subscriptions/routes.py`
- Test: `tests/subscriptions/test_routes.py`

**Interfaces:**

- Consumes: Task 1 — `client.list_invoices(customer_handle)`, `client.get_invoice(handle)`, `client.download_invoice_pdf(url)` ; `handles.customer_handle(user_id)` ; `flask.Response` pour streamer ; `login_required`.
- Produces:

  - `GET /subscriptions/factures/<handle>/pdf` → `Response(pdf_bytes, mimetype="application/pdf")` avec `Content-Disposition: attachment; filename="{filename}"`. 404 si `get_invoice` lève `FrisbiiError(404)` OU si `invoice["customer"] != handles.customer_handle(current_user.id)`.
  - `GET /subscriptions/factures/zip` → prend `list_invoices(customer_handle)`, filtre celles avec `download_url`, garde les 12 premières (liste déjà anti-chronologique), télécharge chacune (try/except par fichier : skip + `logger.warning`), construit le ZIP en mémoire (`zipfile.ZipFile(io.BytesIO())`, noms = filename du content-disposition), renvoie `Response(zip_bytes, mimetype="application/zip")` avec `Content-Disposition: attachment; filename="factures_colibre.zip"`. 404 si aucune facture téléchargeable.

- [ ] **Step 1: Write the failing tests** in `tests/subscriptions/test_routes.py` (fixtures `logged_in_client`, monkeypatch de `frisbii_client.*` comme les tests existants) :
  - `test_invoice_pdf_ok` : `get_invoice` → `{"handle": "inv-1", "customer": "colibre_dev-{uid}", "download_url": "https://pdf.test/inv-1"}` ; `download_invoice_pdf` → `(b"%PDF", "IN-2026-00001.pdf")` ; GET `/subscriptions/factures/inv-1/pdf` → 200, `content_type` application/pdf, body `b"%PDF"`, `Content-Disposition` contient `IN-2026-00001.pdf`.
  - `test_invoice_pdf_autre_customer_404` : `customer` = un autre handle → 404, `download_invoice_pdf` jamais appelé.
  - `test_invoice_pdf_inconnu_404` : `get_invoice` lève `FrisbiiError(404, ...)` → 404.
  - `test_invoice_pdf_sans_login_redirect` : sans session → redirect vers connexion (302/303), comportement `login_required` standard.
  - `test_zip_contient_les_12_dernieres_telechargeables` : `list_invoices` → 14 factures dont 2 sans `download_url` (cancelled) ; `download_invoice_pdf` renvoie un PDF par URL ; GET `/subscriptions/factures/zip` → 200 `application/zip` ; ouvrir le ZIP (`zipfile.ZipFile(io.BytesIO(resp.data))`) → 12 fichiers nommés `IN-2026-*.pdf`.
  - `test_zip_saute_un_pdf_en_echec` : 3 factures téléchargeables, `download_invoice_pdf` lève `FrisbiiError` sur la 2e → ZIP avec 2 fichiers.
  - `test_zip_aucune_facture_404` : `list_invoices` → `[]` → 404.
- [ ] **Step 2: Run to verify they fail**

  Run: `uv run pytest tests/subscriptions/test_routes.py -k "facture or zip or pdf" -v`
  Expected: FAIL (404, route inexistante).

- [ ] **Step 3: Implement** les deux routes dans `src/subscriptions/routes.py` (imports `io`, `zipfile`, `Response` depuis flask ; `handles` déjà importé dans routes.py — vérifier).
- [ ] **Step 4: Run to verify they pass**

  Run: `uv run pytest tests/subscriptions/test_routes.py -v`
  Expected: all PASS.

- [ ] **Step 5: Commit**

  ```bash
  git add src/subscriptions/routes.py tests/subscriptions/test_routes.py
  git commit -m "feat(#155): routes proxy /subscriptions/factures/<handle>/pdf et /zip"
  ```

### Task 3: Section « Mes factures » dans `/compte/abonnement`

**Files:**

- Modify: `src/pages/compte/abonnement.py`
- Test: `tests/subscriptions/test_compte_abonnement.py`

**Interfaces:**

- Consumes: Task 1 — `client.list_invoices`; `handles.customer_handle`; `src.subscriptions.client.FrisbiiError`. La page importe déjà `from src.subscriptions import db, plans` — ajouter `client` et `handles` (ou importer localement dans la fonction, comme elle le fait déjà pour `src.utils.TOUS_ABONNES`).
- Produces: `_invoices_section(user_id: int)` rendue dans `layout()` pour tout utilisateur connecté (appelée après le bloc de statut, avant `_salaire_modal`) :

  - `html.H3("Mes factures")` + bouton `html.A("Télécharger les 12 dernières factures (ZIP)", href="/subscriptions/factures/zip", className="btn btn-outline-secondary btn-sm")` — désactivé (classe `disabled`, `aria-disabled="true"`, `tabindex="-1"`) quand 0 facture.
  - `dbc.Table` avec en-têtes **Date | Montant HT | Statut | PDF**, rendu même quand la liste est vide (ligne « Aucune facture pour le moment. » en `colSpan=4`).
  - Par facture : date `created` au format `JJ/MM/AAAA` ; montant `f"{amount_ex_vat/100:.2f}".replace(".", ",") + " € HT"` ; statut discret (`dbc.Badge` ou `span.text-muted`) : rien pour `settled`, « Paiement échoué » pour `failed`, « Annulée » pour `cancelled` ; PDF : `html.A("Télécharger", href=f"/subscriptions/factures/{handle}/pdf")` si `download_url`, sinon « — ».
  - `try/except FrisbiiError` (et `httpx.RequestError` déjà enveloppé en `FrisbiiError` par le client) autour de `list_invoices` → en-têtes + « Les factures ne sont pas disponibles pour le moment. » + `logger.warning`.

- [ ] **Step 1: Write the failing tests** in `tests/subscriptions/test_compte_abonnement.py` (réutiliser le helper `_layout(monkeypatch, ...)` existant ; monkeypatcher `src.subscriptions.client.list_invoices` via `monkeypatch.setattr(compte_abonnement.client, "list_invoices", ...)`) :
  - `test_section_visible_avec_entetes_sans_factures` : `list_invoices` → `[]` ; assert le rendu contient « Mes factures », les 4 en-têtes (Date, Montant HT, Statut, PDF), « Aucune facture pour le moment. », et le bouton ZIP désactivé.
  - `test_section_affiche_les_factures` : `list_invoices` → 2 factures (`inv-40`: created `2026-12-07T15:25:01.403+00:00`, `amount_ex_vat` 5000, `state` "settled", `download_url` présent ; `inv-12`: `amount_ex_vat` 2000, `state` "failed", `download_url` présent) ; assert « 07/12/2026 », « 50,00 € HT », « 20,00 € HT », « Paiement échoué », 2 liens `/subscriptions/factures/inv-40/pdf` et `/subscriptions/factures/inv-12/pdf`, bouton ZIP actif.
  - `test_section_erreur_api_message_discret` : `list_invoices` lève `client.FrisbiiError(500, "boom")` ; assert « Les factures ne sont pas disponibles pour le moment. » et que le reste de la page (ex. « Abonnement ») est toujours rendu.
- [ ] **Step 2: Run to verify they fail**

  Run: `uv run pytest tests/subscriptions/test_compte_abonnement.py -k "section" -v`
  Expected: FAIL (pas de « Mes factures » dans le rendu).

- [ ] **Step 3: Implement** `_invoices_section` + appel dans `layout()` in `src/pages/compte/abonnement.py`.
- [ ] **Step 4: Run to verify they pass**

  Run: `uv run pytest tests/subscriptions/test_compte_abonnement.py tests/test_nav_compte.py -v`
  Expected: all PASS (la nav compte ne change pas).

- [ ] **Step 5: Commit**

  ```bash
  git add src/pages/compte/abonnement.py tests/subscriptions/test_compte_abonnement.py
  git commit -m "feat(#155): section Mes factures dans /compte/abonnement"
  ```

### Task 4: Vérification de bout en bout

**Files:**

- Test: run full related suites.

- [ ] **Step 1: Run the related suites**

  Run: `uv run pytest tests/subscriptions/ tests/test_nav_compte.py tests/test_compte_pages.py -v`
  Expected: all PASS.

- [ ] **Step 2: Smoke check manuel (optionnel si env de dev lancé)** : avec `FRISBII_API_KEY` réelle, charger `/compte/abonnement` connecté → la section liste les vraies factures (ex. `inv-40`, 50,00 € HT) ; cliquer « Télécharger » → PDF ; bouton ZIP → `factures_colibre.zip`.
- [ ] **Step 3: Commit any fixups** (only if Step 1 or 2 required changes)
