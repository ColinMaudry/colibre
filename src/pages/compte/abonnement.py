from datetime import datetime

import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, dcc, html, register_page
from flask_login import current_user

from src.pages._compte_shell import account_guard, account_shell
from src.subscriptions import client as frisbii_client
from src.subscriptions import db, handles, plans
from src.utils import logger
from src.utils.frontend import format_datetime_french

register_page(
    __name__,
    path="/compte/abonnement",
    title="Abonnement | colibre",
    name="Abonnement",
    description="Gestion de votre abonnement colibre.",
)


def _csrf_input():
    from flask_wtf.csrf import generate_csrf

    return dcc.Input(type="hidden", name="csrf_token", value=generate_csrf())


def _price_text(meta: dict) -> str | None:
    ht = meta.get("prix_ht")
    if ht is None:
        return None
    return f"{ht} € HT / mois ({round(ht * 1.2, 2):g} € TTC)"


def _reabo_button():
    return html.Div(
        [
            dcc.Markdown(
                "[Abonnez-vous](/projet/abonnement) pour accéder aux fonctionnalités réservées "
                "aux abonné·es.",
                className="mb-3",
            ),
        ],
        className="mb-4",
    )


def _free_access_view():
    from src.pages.projet.abonnement import abonnement_features

    return html.Div(
        [
            html.H5(
                "Vous avez temporairement accès à toutes les fonctionnalités",
                className="mb-3",
            ),
            html.P("Votre accès gratuit débloque :"),
            abonnement_features,
            dcc.Markdown(
                "Pensez à copier les liens vers vos vues pour les conserver si vous "
                "ne comptez pas souscrire à un abonnement payant.",
                className="text-muted mt-3",
            ),
        ],
        className="mb-4",
    )


def _trial_view(end):
    from src.pages.projet.abonnement import abonnement_features

    end_text = format_datetime_french(end) if end else None
    titre = (
        f"Essai gratuit jusqu'au {end_text}" if end_text else "Essai gratuit en cours"
    )
    return html.Div(
        [
            html.H5(titre, className="mb-3"),
            html.P(
                "Votre essai débloque les fonctionnalités réservées aux abonné·es :"
            ),
            abonnement_features,
            dcc.Markdown(
                "À la fin de l'essai, rien n'est prélevé : c'est à vous de "
                "démarrer votre abonnement depuis cette page.",
                className="text-muted mt-2",
            ),
            html.P(
                "Vous avez la possibilité d'écourter votre période d'essai et de vous abonner "
                "dès maintenant, ce qui donnera lieu au premier prélèvement :",
                className="text-muted mt-3",
            ),
            html.A(
                "Je m'abonne dès maintenant",
                href="/compte/abonnement/mes-infos",
                className="btn btn-outline-secondary mt-2",
            ),
        ],
        className="mb-4",
    )


def _trial_ended_view():
    return html.Div(
        [
            html.H5("Votre essai gratuit est terminé", className="mb-3"),
            html.P(
                "Les fonctionnalités réservées aux abonné·es ne sont plus "
                "accessibles. Vous pouvez démarrer votre abonnement à tout "
                "moment."
            ),
            html.A(
                "Commencer mon abonnement",
                href="/compte/abonnement/mes-infos",
                className="btn btn-secondary mt-2",
            ),
        ],
        className="mb-4",
    )


def _no_sub_view(tous_abonnes: bool, row):
    if tous_abonnes:
        return _free_access_view()
    blocks = []
    if row is not None and row["status"] == "expired":
        blocks.append(
            dbc.Alert("Votre abonnement a expiré.", color="warning", className="mb-4")
        )
    blocks.append(_reabo_button())
    return html.Div(blocks)


def _resume_payment_block():
    """Bloc affiché sur une ligne `pending`, c'est-à-dire un paiement abandonné.

    Depuis le passage à `prepare_subscription` (src/subscriptions/client.py),
    un checkout non abouti ne laisse aucun abonnement chez Frisbii : `pending`
    veut dire « tentative de souscription à un abonnement sans aller au bout du
    paiement », rien de plus. Il n'y a donc aucun abonnement auquel attacher
    une méthode de paiement — d'où le renvoi vers le parcours normal, qui
    recollecte les informations de facturation puis ouvre une nouvelle session
    de paiement — c'est le même parcours qu'en l'absence d'abonnement, d'où la
    réutilisation de `_reabo_button()` plutôt qu'un bouton dédié.
    """
    return html.Div(
        [
            dbc.Alert(
                dcc.Markdown(
                    "Votre souscription à un abonnement n'a pas abouti : le "
                    "paiement n'a pas été finalisé. Veuillez réessayer ou "
                    "[envoyer un message](/projet/contact).",
                    className="mb-0",
                ),
                color="warning",
                className="mb-3",
            ),
            _reabo_button(),
        ]
    )


def _active_view(row):
    # row["status"] peut valoir "trial" ici sans venir de l'essai applicatif
    # (subscriber_state, qui ne crée aucune ligne subscriptions) : le statut
    # "status" d'une ligne subscriptions est éditable depuis l'admin
    # (src/admin/tables.py), "trial" compris, et une base déployée avant ce
    # chantier peut porter des lignes historiques à ce statut. Accessoirement,
    # webhooks.map_subscription peut aussi le renvoyer si un plan Frisbii
    # restait configuré avec un essai malgré no_trial=True. Les tests
    # d'appartenance ci-dessous incluent donc "trial" au même titre que
    # "active" (cf. db._ACCESS_STATUSES).
    meta = plans.plan_meta(row["plan"]) or {"label": row["plan"]}
    # Horodatages Frisbii en UTC : affichés en heure de Paris et avec l'heure,
    # une fin d'essai de quelques jours se jouant à l'heure près.
    end = (
        format_datetime_french(row["current_period_end"])
        if row["current_period_end"]
        else None
    )
    blocks = [html.P(html.Strong(meta["label"]), className="mb-1")]
    price = _price_text(meta)
    if price:
        blocks.append(html.P(price, className="text-muted mb-3"))

    if row["status"] == "pending":
        blocks.append(_resume_payment_block())
    elif row["status"] == "cancelled":
        texte = (
            f"Abonnement résilié, actif jusqu'au {end}."
            if end
            else "Abonnement résilié."
        )
        blocks.append(dbc.Alert(texte, color="warning"))
        if db.period_end_in_future(row["current_period_end"]):
            blocks.append(
                html.Form(
                    method="POST",
                    action="/subscriptions/reactivate",
                    children=[
                        _csrf_input(),
                        html.Button(
                            "Je me réabonne",
                            type="submit",
                            className="btn btn-outline-secondary mt-3",
                        ),
                    ],
                )
            )
        else:
            # Période payée dépassée : Frisbii refuse l'uncancel (abonnement
            # déjà "expired" côté Reepay, même si le webhook correspondant
            # n'est pas encore arrivé côté colibre) — seul le parcours de
            # souscription normale peut créer un nouvel abonnement.
            blocks.append(
                html.A(
                    "Je me réabonne",
                    href="/compte/abonnement/mes-infos",
                    className="btn btn-outline-secondary mt-3",
                )
            )
    elif row["status"] == "active" and end:
        blocks.append(html.P(f"Prochaine facturation et prélèvement : {end}"))

    if row["status"] in ("trial", "active"):
        blocks.append(
            html.A(
                "Configurer mon abonnement",
                href="/compte/abonnement/mes-infos",
                className="btn btn-outline-secondary mt-3 me-2",
            )
        )

    if row["status"] in ("trial", "active"):
        blocks.append(
            html.Form(
                method="POST",
                action="/subscriptions/change-payment-method",
                children=[
                    _csrf_input(),
                    html.Button(
                        "Changer de méthode de paiement",
                        type="submit",
                        className="btn btn-outline-secondary mt-3 me-2",
                    ),
                ],
                style={"display": "inline-block"},
            )
        )

    if row["status"] in ("trial", "active"):
        blocks.append(
            html.Button(
                "Me désabonner",
                id="resiliation-trigger",
                n_clicks=0,
                className="btn btn-outline-danger mt-3",
            )
        )

    return html.Div(blocks)


def _resiliation_modal(end_raw):
    end = format_datetime_french(end_raw) if end_raw else None
    if end:
        body_text = (
            f"Êtes-vous sûr de vouloir mettre fin à votre abonnement ? "
            f"Vous resterez abonné jusqu'à la date anniversaire, le {end}."
        )
    else:
        body_text = "Êtes-vous sûr de vouloir mettre fin à votre abonnement ?"
    return dbc.Modal(
        [
            dbc.ModalHeader(dbc.ModalTitle("Résilier l'abonnement")),
            dbc.ModalBody(body_text),
            dbc.ModalFooter(
                [
                    dbc.Button(
                        "Annuler",
                        id="resiliation-annuler",
                        color="secondary",
                        className="me-2",
                        n_clicks=0,
                    ),
                    html.Form(
                        method="POST",
                        action="/subscriptions/cancel",
                        children=[
                            _csrf_input(),
                            html.Button(
                                "Je suis sûr",
                                type="submit",
                                className="btn btn-danger",
                            ),
                        ],
                        style={"display": "inline"},
                    ),
                ]
            ),
        ],
        id="resiliation-modal",
        is_open=False,
    )


def _feedback(query):
    msgs = {
        "succes": (
            "Merci, votre abonnement est activé. Bonne exploration !",
            "success",
        ),
        "annule": ("Paiement annulé.", "secondary"),
    }
    out = []
    if query.get("paiement") in msgs:
        text, color = msgs[query["paiement"]]
        out.append(dbc.Alert(text, color=color))
    if query.get("resiliation") == "ok":
        out.append(dbc.Alert("Votre abonnement a été résilié.", color="info"))
    if query.get("reactivation") == "ok":
        out.append(dbc.Alert("Votre abonnement a été réactivé.", color="success"))
    if query.get("carte") == "succes":
        out.append(dbc.Alert("Méthode de paiement mise à jour.", color="success"))
    if query.get("carte") == "annule":
        out.append(dbc.Alert("Modification annulée.", color="secondary"))
    if query.get("error") == "frisbii":
        out.append(
            dbc.Alert(
                "Une erreur est survenue avec le service de paiement.", color="primary"
            )
        )
    if query.get("maj") == "succes":
        out.append(dbc.Alert("Votre abonnement a été mis à jour.", color="success"))
    return out


_salaire_modal = dbc.Modal(
    [
        dbc.ModalHeader(dbc.ModalTitle("Salaire médian — coût employeur")),
        dbc.ModalBody(html.Img(src="/assets/salaire.png", style={"width": "100%"})),
    ],
    id="salaire-modal",
    size="lg",
    is_open=False,
)


@callback(
    Output("salaire-modal", "is_open"),
    Input("salaire-modal-trigger", "n_clicks"),
    prevent_initial_call=True,
)
def _open_salaire_modal(_):
    return True


@callback(
    Output("resiliation-modal", "is_open"),
    Input("resiliation-trigger", "n_clicks"),
    Input("resiliation-annuler", "n_clicks"),
    State("resiliation-modal", "is_open"),
    prevent_initial_call=True,
)
def _toggle_resiliation(_, __, is_open):
    return not is_open


def _format_date_annee(created) -> str:
    """Date de facturation au format JJ/MM/AAAA (l'horodatage Frisbii est en UTC,
    c'est la date d'émission officielle de la facture : pas de conversion)."""
    try:
        d = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return str(created)
    return f"{d.day:02d}/{d.month:02d}/{d.year:04d}"


def _format_montant_ht(amount_ex_vat) -> str:
    """Montant HT en centimes (champ Frisbii `amount_ex_vat`) → « 50,00 € HT »."""
    if amount_ex_vat is None:
        return "—"
    return f"{amount_ex_vat / 100:.2f}".replace(".", ",") + " € HT"


def _statut_facture(state) -> str:
    if not state or state == "settled":
        return ""
    return {
        "failed": "Paiement échoué",
        "cancelled": "Annulée",
        "dunning": "En relance",
        "pending": "En attente de paiement",
    }.get(state, state)


def _invoices_section(user_id: int):
    """Section « Mes factures » : toujours rendue (en-têtes compris), même sans
    facture, pour que l'utilisateur repère où seront ses factures (#155).

    Liste lue en live depuis l'API Frisbii à chaque chargement ; une erreur API
    affiche un message discret dans la section sans casser la page.
    """
    cust = handles.customer_handle(user_id)
    try:
        invoices = frisbii_client.list_invoices(cust)
    except Exception:
        # Toute erreur (Frisbii ou inattendue) : message discret dans la
        # section, jamais de 500 sur la page compte.
        logger.exception("Frisbii : liste des factures de %s impossible", cust)
        invoices = None

    has_invoices = bool(invoices)
    # Vrai html.A (pas dbc.Button) : le renderer natif Dash pose target sur le
    # <a> DOM quoi qu'il arrive ; un dbc.Button peut perdre target au rendu React
    # selon le bundle servi, et le routeur Dash intercepte alors le clic sur
    # cette route Flask interne (404 clientside).
    zip_btn = html.A(
        "Télécharger les 12 dernières factures (ZIP)",
        href="/subscriptions/factures/zip",
        className="btn btn-outline-secondary btn-sm"
        + ("" if has_invoices else " disabled"),
        target="_blank",
        **({} if has_invoices else {"aria-disabled": "true", "tabIndex": -1}),
    )
    header = html.Div(
        [html.H3("Mes factures", className="mb-0"), zip_btn],
        className="d-flex align-items-center justify-content-between mb-3 mt-5",
    )

    # Style épuré des lignes de /compte/vues (views_table) : en-tête fw-bold,
    # lignes en divs flex, pas de tableau bordé.
    entete = html.Div(
        [
            html.Span("Date", className="flex-grow-1"),
            html.Span("Montant HT"),
            html.Span("Statut"),
            html.Span("PDF"),
        ],
        className="facture-row d-flex align-items-center gap-2 mb-2 fw-bold",
    )
    if invoices is None:
        message = html.Div(
            "Les factures ne sont pas disponibles pour le moment.",
            className="text-muted",
        )
    elif not invoices:
        message = html.Div("Aucune facture pour le moment.", className="text-muted")
    else:
        message = html.Div([_invoice_row(inv) for inv in invoices])
    # En-tête toujours rendu, même sans facture : l'utilisateur repère où
    # seront ses factures.
    return html.Div([header, entete, message])


def _invoice_row(inv) -> html.Div:
    if inv.get("download_url"):
        action = html.A(
            "Télécharger",
            href=f"/subscriptions/factures/{inv['handle']}/pdf",
            className="btn btn-link btn-sm",
            target="_blank",
        )
    else:
        action = html.Span("—", className="text-muted")
    return html.Div(
        [
            html.Span(_format_date_annee(inv.get("created")), className="flex-grow-1"),
            html.Span(_format_montant_ht(inv.get("amount_ex_vat"))),
            html.Span(_statut_facture(inv.get("state")), className="text-muted"),
            action,
        ],
        className="facture-row d-flex align-items-center gap-2 mb-2",
    )


def _tous_abonnes_banner():
    from src.utils import TOUS_ABONNES

    if not TOUS_ABONNES:
        return None
    return dbc.Alert(
        "Les fonctionnalités normalement accessibles contre un abonnement sont temporairement accessibles gratuitement.",
        color="info",
    )


def _show_active_view(row) -> bool:
    return row is not None and row["status"] not in ("failed", "expired")


def layout(**query):
    guard = account_guard("/compte/abonnement", require_subscription=False)
    if guard is not None:
        return guard

    row = db.get_current(current_user.id) if current_user.is_authenticated else None

    body = [html.H2("Abonnement", className="mb-4")]
    banner = _tous_abonnes_banner()
    if banner is not None:
        body.append(banner)
    body.extend(_feedback(query))

    from src.utils import TOUS_ABONNES

    # Un essai en cours doit rester visible même après un abandon de paiement :
    # sans ce cas particulier, `_show_active_view` (vrai pour "pending")
    # masquerait la date de fin d'essai dès la création de la ligne "pending"
    # (create_pending), et rien ne réapparaîtrait à la fin de l'essai — la
    # personne resterait bloquée sur « Reprendre le paiement » indéfiniment.
    pending_during_trial = (
        row is not None
        and row["status"] == "pending"
        and not TOUS_ABONNES
        and db.trial_active(current_user.id)
    )

    if pending_during_trial:
        body.append(_trial_view(db.trial_ends_at(current_user.id)))
        body.append(_resume_payment_block())
    elif _show_active_view(row):
        body.append(_active_view(row))
        body.append(_resiliation_modal(row["current_period_end"]))
    elif TOUS_ABONNES:
        body.append(_no_sub_view(True, row))
    elif db.trial_active(current_user.id):
        body.append(_trial_view(db.trial_ends_at(current_user.id)))
    elif db.trial_ends_at(current_user.id) is not None:
        body.append(_trial_ended_view())
    else:
        body.append(_no_sub_view(False, row))

    body.append(_invoices_section(current_user.id))
    body.append(_salaire_modal)
    return account_shell("abonnement", html.Div(body))
