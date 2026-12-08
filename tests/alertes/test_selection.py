import json
from datetime import date

import pytest

from src.alertes.selection import (
    VueIllisible,
    est_due,
    repere_actuel,
    selectionner,
)
from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS
from tests.alertes.conftest import MAX_HORODATAGE, R0, R1, inserer_attribution

VUE_VIDE = '{"ast": null, "columnState": []}'
VUE_MONTANT = json.dumps(
    {
        "ast": {
            "t": "cond",
            "column": "montant_rationalise",
            "operator": "gt",
            "value": 100,
        }
    }
)


def test_est_due():
    assert est_due("quotidienne", date(2026, 12, 4))  # vendredi
    assert not est_due("quotidienne", date(2026, 12, 5))  # samedi
    assert est_due("hebdomadaire", date(2026, 12, 7))  # lundi
    assert not est_due("hebdomadaire", date(2026, 12, 8))  # mardi


def test_repere_actuel(con_alertes):
    assert repere_actuel(ATTRIBUTIONS) == MAX_HORODATAGE


def test_repere_actuel_table_vide(con_alertes):
    con_alertes.execute("DELETE FROM attributions")
    assert repere_actuel(ATTRIBUTIONS) is None


def test_fenetre_nouveaux_modifies(con_alertes):
    nouveaux, modifies = selectionner(ATTRIBUTIONS, VUE_VIDE, R0, R1)
    assert sorted(nouveaux.lignes["uid"]) == ["A", "E"]
    assert nouveaux.nombre == 2
    assert modifies.lignes["uid"].to_list() == ["B"]
    assert modifies.nombre == 1


def test_ajoutee_et_modifiee_dans_la_fenetre_compte_comme_nouvelle(con_alertes):
    inserer_attribution(
        con_alertes, "F", "2026-12-01T08:00:00+00:00", "2026-12-01T09:00:00+00:00"
    )
    nouveaux, modifies = selectionner(ATTRIBUTIONS, VUE_VIDE, R0, R1)
    assert "F" in nouveaux.lignes["uid"].to_list()
    assert "F" not in modifies.lignes["uid"].to_list()


def test_filtre_de_la_vue(con_alertes):
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_MONTANT, R0, R1)
    assert nouveaux.lignes["uid"].to_list() == ["A"]


def test_regroupement_titulaires(con_alertes):
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_MONTANT, R0, R1)
    titulaires = nouveaux.lignes["titulaires"].to_list()[0]
    assert [t["nom"] for t in titulaires] == ["Alpha", "Zeta"]
    assert [t["dep"] for t in titulaires] == ["29", "35"]
    assert nouveaux.nombre == 1


def test_limite_30(con_alertes):
    for i in range(35):
        inserer_attribution(con_alertes, f"N{i:02}", "2026-12-01T10:00:00+00:00")
    nouveaux, _ = selectionner(ATTRIBUTIONS, VUE_VIDE, R0, R1)
    assert nouveaux.nombre == 37
    assert nouveaux.lignes.height == 30


def test_ao(con_alertes):
    nouveaux, modifies = selectionner(APPELS_DOFFRES, VUE_VIDE, R0, R1)
    assert nouveaux.lignes["uid"].to_list() == ["S_1_1"]
    assert nouveaux.nombre == 1
    assert modifies.lignes["uid"].to_list() == ["S_2_1"]
    assert {"urlAvis", "lotId", "lotIntitule", "montantEstime"} <= set(
        nouveaux.lignes.columns
    )


def test_vue_illisible(con_alertes):
    with pytest.raises(VueIllisible):
        selectionner(ATTRIBUTIONS, "objet=ancien", R0, R1)
