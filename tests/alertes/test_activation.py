import pytest

from src.alertes import activation
from src.alertes.activation import changer_alerte
from src.auth import db as auth_db
from src.saved_views import db as vues_db

R1 = "2026-12-02T07:00:00+00:00"
R2 = "2026-12-03T07:00:00+00:00"


@pytest.fixture
def vue(users_db_path, monkeypatch):
    auth_db.init_schema()
    vues_db.init_schema()
    uid = auth_db.create_user("v@ex.fr", "hash")
    vues_db.upsert(uid, "tableau", "V", '{"ast": null}')
    view_id = vues_db.list_views(uid, "tableau")[0]["id"]
    monkeypatch.setattr(activation, "repere_actuel", lambda jeu: R1)
    return view_id, uid


def _ligne(vue):
    row = vues_db.get(*vue)
    return row["alerte_frequence"], row["alerte_repere"]


def test_activation_pose_le_repere(vue):
    changer_alerte(*vue, "quotidienne")
    assert _ligne(vue) == ("quotidienne", R1)


def test_changement_de_frequence_garde_le_repere(vue, monkeypatch):
    changer_alerte(*vue, "quotidienne")
    monkeypatch.setattr(activation, "repere_actuel", lambda jeu: R2)
    changer_alerte(*vue, "hebdomadaire")
    assert _ligne(vue) == ("hebdomadaire", R1)


def test_desactivation_puis_reactivation(vue, monkeypatch):
    changer_alerte(*vue, "quotidienne")
    changer_alerte(*vue, None)
    assert _ligne(vue) == (None, None)
    monkeypatch.setattr(activation, "repere_actuel", lambda jeu: R2)
    changer_alerte(*vue, "quotidienne")
    assert _ligne(vue) == ("quotidienne", R2)


def test_vue_d_un_autre_inchangee(vue):
    view_id, uid = vue
    autre = auth_db.create_user("autre@ex.fr", "hash")
    changer_alerte(view_id, autre, "quotidienne")
    assert _ligne(vue) == (None, None)
