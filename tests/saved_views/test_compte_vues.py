from src.pages import _compte_shell as shell


def test_vues_section_is_gated_subscription():
    section = next(s for s in shell.SECTIONS if s["key"] == "vues")
    assert section["href"] == "/compte/vues"
    assert section["require_subscription"] is True


def test_vues_hidden_without_subscription():
    keys = {s["key"] for s in shell.visible_sections(has_subscription=False)}
    assert "vues" not in keys


def test_vues_visible_with_subscription():
    keys = {s["key"] for s in shell.visible_sections(has_subscription=True)}
    assert "vues" in keys


def test_vues_page_liste_les_deux_jeux(users_db_path):
    import src.app  # noqa: F401  # instancie l'app → register_page()
    from src.auth import db as auth_db
    from src.pages.compte import vues
    from src.saved_views import db as saved_views_db

    auth_db.init_schema()
    saved_views_db.init_schema()
    uid = auth_db.create_user("v@ex.fr", "hash")
    saved_views_db.upsert(uid, "tableau", "Vue marchés", "a")
    saved_views_db.upsert(uid, "tableau-appels-doffres", "Vue AO", "b")
    text = str(vues._views_list(uid))
    assert "Vue marchés" in text and "Vue AO" in text
    assert "Données" in text
    assert "Attributions" in text and "Appels d'offres" in text
