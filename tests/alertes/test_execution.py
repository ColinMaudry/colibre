from datetime import date

import pytest

from src.alertes import execution
from src.alertes.execution import executer_alertes
from src.auth import db as auth_db
from src.saved_views import db as vues_db
from tests.alertes.conftest import MAX_HORODATAGE, R0

VENDREDI = date(2026, 12, 4)
LUNDI = date(2026, 12, 7)
MARDI = date(2026, 12, 8)
VUE_VIDE = '{"ast": null, "columnState": []}'
VUE_SANS_RESULTAT = (
    '{"ast": {"t": "cond", "column": "montant_rationalise", '
    '"operator": "gt", "value": 1000000}}'
)


class FauxEnvoi:
    def __init__(self, erreur_pour=None):
        self.appels = []
        self.erreur_pour = erreur_pour

    def __call__(self, to, subject, html, text):
        if self.erreur_pour and self.erreur_pour in subject:
            raise RuntimeError("Brevo indisponible")
        self.appels.append((to, subject, html, text))


@pytest.fixture
def base(users_db_path, con_alertes, monkeypatch):
    auth_db.init_schema()
    vues_db.init_schema()
    monkeypatch.setattr(execution, "_a_acces", lambda user_id: True)


def _utilisateur(email="v@ex.fr", verifie=True):
    uid = auth_db.create_user(email, "hash")
    if verifie:
        auth_db.set_email_verified(uid)
    return uid


def _vue(uid, nom="V", frequence="quotidienne", repere=R0, query=VUE_VIDE):
    vues_db.upsert(uid, "tableau", nom, query)
    view_id = next(
        v["id"] for v in vues_db.list_views(uid, "tableau") if v["name"] == nom
    )
    vues_db.set_alerte(view_id, uid, frequence, repere)
    return view_id


def _repere(view_id, uid):
    return vues_db.get(view_id, uid)["alerte_repere"]


def test_envoie_et_avance_le_repere(base):
    uid = _utilisateur()
    view_id = _vue(uid)
    envoi = FauxEnvoi()
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert rapport.envoyees == [view_id]
    assert len(envoi.appels) == 1
    to, subject, html, text = envoi.appels[0]
    assert to == "v@ex.fr"
    assert subject == "3 nouvelles attributions et 1 modifiée pour la vue V"  # A, D, E
    assert _repere(view_id, uid) == MAX_HORODATAGE


def test_hebdomadaire_seulement_le_lundi(base):
    uid = _utilisateur()
    view_id = _vue(uid, frequence="hebdomadaire")
    envoi = FauxEnvoi()
    assert executer_alertes(MARDI, envoyer=envoi).envoyees == []
    assert _repere(view_id, uid) == R0
    assert executer_alertes(LUNDI, envoyer=envoi).envoyees == [view_id]


def test_quotidienne_pas_le_weekend(base):
    uid = _utilisateur()
    _vue(uid)
    assert executer_alertes(date(2026, 12, 6), envoyer=FauxEnvoi()).envoyees == []


def test_ignore_sans_acces(base, monkeypatch):
    uid = _utilisateur()
    view_id = _vue(uid)
    monkeypatch.setattr(execution, "_a_acces", lambda user_id: False)
    envoi = FauxEnvoi()
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert rapport.ignorees == [view_id] and envoi.appels == []
    assert _repere(view_id, uid) == R0


def test_ignore_email_non_verifie(base):
    uid = _utilisateur(verifie=False)
    view_id = _vue(uid)
    envoi = FauxEnvoi()
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert rapport.ignorees == [view_id] and envoi.appels == []
    assert _repere(view_id, uid) == R0


def test_echec_envoi_garde_le_repere_et_continue(base):
    uid = _utilisateur()
    en_echec = _vue(uid, nom="Echec")
    envoyee = _vue(uid, nom="Ok")
    envoi = FauxEnvoi(erreur_pour="Echec")
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert [view_id for view_id, _ in rapport.echecs] == [en_echec]
    assert rapport.envoyees == [envoyee]
    assert _repere(en_echec, uid) == R0
    assert _repere(envoyee, uid) == MAX_HORODATAGE


def test_rien_de_nouveau_pas_d_email_mais_repere_avance(base):
    uid = _utilisateur()
    view_id = _vue(uid, query=VUE_SANS_RESULTAT)
    envoi = FauxEnvoi()
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert envoi.appels == [] and rapport.echecs == []
    assert _repere(view_id, uid) == MAX_HORODATAGE


def test_repere_a_jour_rien_a_faire(base):
    uid = _utilisateur()
    _vue(uid, repere=MAX_HORODATAGE)
    envoi = FauxEnvoi()
    rapport = executer_alertes(VENDREDI, envoyer=envoi)
    assert envoi.appels == [] and rapport.echecs == [] and rapport.envoyees == []


def test_repere_nul_pose_le_repere_sans_envoyer(base):
    uid = _utilisateur()
    view_id = _vue(uid, repere=None)
    envoi = FauxEnvoi()
    executer_alertes(VENDREDI, envoyer=envoi)
    assert envoi.appels == []
    assert _repere(view_id, uid) == MAX_HORODATAGE


def test_vue_illisible_ignoree_pas_en_echec(base):
    uid = _utilisateur()
    view_id = _vue(uid, query="objet=ancien")
    rapport = executer_alertes(VENDREDI, envoyer=FauxEnvoi())
    assert rapport.ignorees == [view_id] and rapport.echecs == []
    assert _repere(view_id, uid) == R0
