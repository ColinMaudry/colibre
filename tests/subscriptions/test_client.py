import pytest

from src.subscriptions import client


def test_auth_and_base_url_used(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](200, {"handle": "colibre-1"}))
    client.get_customer("colibre-1")
    call = fake_httpx["calls"][0]
    assert call["url"] == "https://api.test/v1/customer/colibre-1"
    assert call["auth"] == ("priv_test", "")


def test_get_customer(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](200, {"handle": "colibre-1"}))
    result = client.get_customer("colibre-1")
    assert result == {"handle": "colibre-1"}


def test_update_customer(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](200, {"handle": "colibre-1"}))
    client.update_customer("colibre-1", {"email": "a@b.fr"})
    call = fake_httpx["calls"][0]
    assert call["method"] == "PUT"
    assert call["json"] == {"email": "a@b.fr"}


def test_create_subscription_session_with_customer_handle(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200,
            {"id": "cs_1", "url": "https://checkout.reepay.com/#/subscription/cs_1"},
        )
    )
    url = client.create_subscription_session(
        "plan_simple",
        "abo-1-1",
        "https://app/ok",
        "https://app/ko",
        no_trial=False,
        customer_handle="colibre-1",
    )
    assert url == "https://checkout.reepay.com/#/subscription/cs_1"

    session_call = fake_httpx["calls"][0]
    assert (
        session_call["url"]
        == "https://checkout-api.frisbii.com/v1/session/subscription"
    )
    body = session_call["json"]
    assert body["accept_url"] == "https://app/ok"
    assert body["cancel_url"] == "https://app/ko"
    # `subscription` désignerait un abonnement déjà créé : c'est précisément ce
    # qu'on ne veut plus faire avant le paiement.
    assert "subscription" not in body
    prepared = body["prepare_subscription"]
    assert prepared["plan"] == "plan_simple"
    assert prepared["handle"] == "abo-1-1"
    assert prepared["customer"] == "colibre-1"
    # CreatePreparedSubscription ne connaît pas signup_method : c'est la session
    # de checkout qui collecte le moyen de paiement.
    assert "signup_method" not in prepared
    assert "generate_handle" not in prepared


def test_create_subscription_session_ne_cree_pas_l_abonnement_avant_paiement(
    fake_httpx,
):
    """Aucun POST /v1/subscription : l'abonnement n'existe qu'après paiement.

    Le créer d'abord le rendait `active` sans moyen de paiement chez Frisbii ;
    un checkout abandonné laissait alors un abonnement actif, donc un accès
    complet sans avoir jamais payé.
    """
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"url": "https://checkout.reepay.com/#/subscription/cs_9"}
        )
    )
    client.create_subscription_session(
        "plan_simple",
        "abo-1-9",
        "https://app/ok",
        "https://app/ko",
        no_trial=True,
        customer_handle="colibre-1",
    )
    assert [call["url"] for call in fake_httpx["calls"]] == [
        "https://checkout-api.frisbii.com/v1/session/subscription"
    ]


def test_create_subscription_session_with_create_customer(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"url": "https://checkout.reepay.com/#/subscription/cs_3"}
        )
    )
    client.create_subscription_session(
        "plan_simple",
        "abo-1-3",
        "https://app/ok",
        "https://app/ko",
        no_trial=True,
        create_customer={"handle": "colibre-1", "email": "a@b.fr"},
    )
    prepared = fake_httpx["calls"][0]["json"]["prepare_subscription"]
    assert prepared["create_customer"] == {"handle": "colibre-1", "email": "a@b.fr"}
    assert "customer" not in prepared


def test_create_subscription_session_no_trial(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"url": "https://checkout.reepay.com/#/subscription/cs_2"}
        )
    )
    client.create_subscription_session(
        "plan_simple",
        "abo-1-2",
        "https://app/ok",
        "https://app/ko",
        no_trial=True,
        customer_handle="colibre-1",
    )
    prepared = fake_httpx["calls"][0]["json"]["prepare_subscription"]
    assert prepared["no_trial"] is True


def test_create_subscription_session_requires_no_trial_kwarg():
    """Revue #132 : no_trial est le seul flag qui empêche un prélèvement
    automatique en sortie d'essai. Il doit être obligatoire, sans défaut,
    pour qu'un futur appelant qui l'omet échoue bruyamment plutôt que de
    réintroduire silencieusement le comportement banni."""
    with pytest.raises(TypeError):
        client.create_subscription_session(
            "plan_simple",
            "abo-1-3",
            "https://app/ok",
            "https://app/ko",
            customer_handle="colibre-1",
        )


def test_http_error_raises_frisbii_error(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](500, {"error": "boom"}))
    with pytest.raises(client.FrisbiiError) as exc:
        client.get_plan("plan_simple")
    assert exc.value.status_code == 500


def test_get_payment_info_url_appends_query_params(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200,
            {
                "handle": "abo-1-1",
                "hosted_page_links": {
                    "payment_info": "https://checkout.reepay.com/#/subscription/pay/en_GB/x/abo-1-1"
                },
            },
        )
    )
    url = client.get_payment_info_url(
        "abo-1-1",
        "https://app/compte/abonnement?carte=succes",
        "https://app/compte/abonnement?carte=annule",
    )
    assert url.startswith(
        "https://checkout.reepay.com/#/subscription/pay/en_GB/x/abo-1-1"
    )
    assert "accept_url=https%3A%2F%2Fapp%2Fcompte%2Fabonnement%3Fcarte%3Dsucces" in url
    assert "cancel_url=https%3A%2F%2Fapp%2Fcompte%2Fabonnement%3Fcarte%3Dannule" in url


def test_get_payment_info_url_merges_existing_query_string(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200,
            {
                "handle": "abo-1-2",
                "hosted_page_links": {
                    "payment_info": "https://checkout.reepay.com/pay/abo-1-2?locale=fr"
                },
            },
        )
    )
    url = client.get_payment_info_url("abo-1-2", "https://app/ok", "https://app/ko")
    assert "locale=fr" in url
    assert "accept_url=https%3A%2F%2Fapp%2Fok" in url
    assert "cancel_url=https%3A%2F%2Fapp%2Fko" in url


def test_change_subscription_sends_timing_and_plan(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](200, {"handle": "abo-1-1"}))
    client.change_subscription("abo-1-1", "plan_soutien", timing="renewal")
    call = fake_httpx["calls"][0]
    assert call["method"] == "PUT"
    assert call["url"] == "https://api.test/v1/subscription/abo-1-1"
    assert call["json"] == {"timing": "renewal", "plan": "plan_soutien"}


def test_change_subscription_immediate_timing(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](200, {"handle": "abo-1-2"}))
    client.change_subscription("abo-1-2", "plan_simple", timing="immediate")
    assert fake_httpx["calls"][0]["json"]["timing"] == "immediate"


def _invoice(handle, created, **extra):
    inv = {
        "handle": handle,
        "customer": "colibre-1",
        "state": "settled",
        "created": created,
        "amount_ex_vat": 5000,
        "currency": "EUR",
        "download_url": f"https://pdf.test/{handle}",
    }
    inv.update(extra)
    return inv


def test_list_invoices_appelle_l_api_avec_customer_et_from(fake_httpx):
    content = [_invoice("inv-2", "2026-12-07T15:25:01+00:00")]
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"content": content, "count": 1, "range": "created"}
        )
    )
    result = client.list_invoices("colibre-1")
    call = fake_httpx["calls"][0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.test/v1/list/invoice"
    assert call["params"] == {
        "customer": "colibre-1",
        "from": "2020-01-01",
        "size": 100,
    }
    assert call["timeout"] == 5.0
    assert result == content


def test_list_invoices_pagine_au_dela_de_100(fake_httpx):
    page1 = [
        _invoice(f"inv-{i}", f"2026-12-{i:02d}T10:00:00+00:00") for i in range(1, 101)
    ]
    page2 = [
        _invoice(f"inv-{i}", f"2026-10-{i - 100:02d}T10:00:00+00:00")
        for i in range(101, 151)
    ]
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"content": page1, "count": 150, "range": "created"}
        )
    )
    fake_httpx["queue"].append(
        fake_httpx["Response"](
            200, {"content": page2, "count": 150, "range": "created"}
        )
    )
    result = client.list_invoices("colibre-1")
    assert len(fake_httpx["calls"]) == 2
    assert fake_httpx["calls"][1]["params"]["to"] == page1[-1]["created"]
    assert len(result) == 150


def test_list_invoices_customer_inconnu_retourne_liste_vide(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](200, {"content": [], "count": 0, "range": "created"})
    )
    assert client.list_invoices("colibre-999") == []
    assert len(fake_httpx["calls"]) == 1


def test_get_invoice(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](200, {"handle": "inv-40", "customer": "colibre-1"})
    )
    result = client.get_invoice("inv-40")
    assert result["handle"] == "inv-40"
    call = fake_httpx["calls"][0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.test/v1/invoice/inv-40"


def test_get_invoice_404_leve_frisbii_error(fake_httpx):
    fake_httpx["queue"].append(
        fake_httpx["Response"](404, {"error": "Invoice not found"})
    )
    with pytest.raises(client.FrisbiiError) as exc_info:
        client.get_invoice("inv-999999")
    assert exc_info.value.status_code == 404


def test_download_invoice_pdf_retourne_bytes_et_filename(fake_httpx):
    class PdfResponse:
        status_code = 200
        content = b"%PDF-1.4 fake"
        headers = {"content-disposition": 'attachment; filename="IN-2026-00041.pdf"'}
        text = ""

        def json(self):
            raise AssertionError("le PDF ne se parse pas en JSON")

    fake_httpx["queue"].append(PdfResponse())
    data, filename = client.download_invoice_pdf("https://pdf.test/inv-40")
    call = fake_httpx["calls"][0]
    assert call["method"] == "GET"
    assert call["url"] == "https://pdf.test/inv-40"
    assert call["auth"] == ("priv_test", "")
    assert data == b"%PDF-1.4 fake"
    assert filename == "IN-2026-00041.pdf"


def test_download_invoice_pdf_sans_content_disposition_utilise_fallback(fake_httpx):
    class PdfResponse:
        status_code = 200
        content = b"%PDF-1.4 fake"
        headers = {}
        text = ""

    fake_httpx["queue"].append(PdfResponse())
    _, filename = client.download_invoice_pdf("https://pdf.test/inv-40")
    assert filename == "facture.pdf"


def test_download_invoice_pdf_erreur_leve_frisbii_error(fake_httpx):
    fake_httpx["queue"].append(fake_httpx["Response"](500, {"error": "boom"}))
    with pytest.raises(client.FrisbiiError) as exc_info:
        client.download_invoice_pdf("https://pdf.test/inv-40")
    assert exc_info.value.status_code == 500


def test_list_invoices_reponse_200_non_json_leve_frisbii_error(fake_httpx):
    """Un 200 non décodable (page d'erreur proxy, réponse tronquée) doit lever
    FrisbiiError, pas JSONDecodeError — sinon toute la page compte 500."""
    import json as _json

    class BadJsonResponse:
        status_code = 200
        text = "<html>proxy error</html>"

        def json(self):
            raise _json.JSONDecodeError("Expecting value", "<html>", 0)

    fake_httpx["queue"].append(BadJsonResponse())
    with pytest.raises(client.FrisbiiError):
        client.list_invoices("colibre-1")
