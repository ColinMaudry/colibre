from src.datasets import ATTRIBUTIONS
from src.utils.grid import fetch_grid_page


def test_marches_redirige_en_301():
    from src.app import app

    r = app.server.test_client().get("/marches/abc?x=1")
    assert r.status_code == 301
    assert r.headers["Location"].endswith("/attributions/abc?x=1")


def test_marches_redirige_sans_query_string():
    from src.app import app

    r = app.server.test_client().get("/marches/abc")
    assert r.status_code == 301
    assert r.headers["Location"].endswith("/attributions/abc")


def test_loupe_attributions():
    rows, _, _ = fetch_grid_page(ATTRIBUTIONS, None, None, 0, 10, operateurs=False)
    assert 'href="/attributions/1"' in rows[0]["marche"]


def test_marches_redirige_query_string_non_utf8():
    from src.app import app

    r = app.server.test_client().get("/marches/abc?x=%FF")
    assert r.status_code == 301
    assert "/attributions/abc?" in r.headers["Location"]


def test_marches_encode_uid():
    from src.app import app

    r = app.server.test_client().get("/marches/a%20b")
    assert r.status_code == 301
    assert r.headers["Location"].endswith("/attributions/a%20b")
