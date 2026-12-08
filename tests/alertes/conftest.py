"""Fixtures des alertes : DuckDB en mémoire substituée à `src.db.conn`.

Les tables n'ont que les colonnes lues par `src.alertes.selection`, avec les
horodatages d'ingestion `ajoute_le` / `modification_ajoutee_le` publiés par
decp-processing.

Repère des tests : R0 ; borne : R1. Attributions :
- A : ajoutée entre R0 et R1, deux titulaires, montant 500 ;
- B : ajoutée avant R0, modifiée entre R0 et R1, montant 200 ;
- C : ajoutée et modifiée avant R0 ;
- D : ajoutée après R1 (porte le repère actuel, `MAX_HORODATAGE`) ;
- E : ajoutée entre R0 et R1, montant 50.
Appels d'offres : S_1_1 ajouté entre R0 et R1, S_2_1 modifié entre R0 et R1.
"""

import duckdb
import pytest

R0 = "2026-12-01T07:00:00+00:00"
R1 = "2026-12-02T07:00:00+00:00"
MAX_HORODATAGE = "2026-12-02T09:00:00+00:00"

_ATTRIBUTIONS = """
CREATE TABLE attributions (
    uid VARCHAR, objet VARCHAR, acheteur_id VARCHAR, acheteur_nom VARCHAR,
    acheteur_departement_code VARCHAR, "lieuExecution_code" VARCHAR,
    montant_rationalise DOUBLE, "dateNotification" DATE,
    titulaire_id VARCHAR, titulaire_nom VARCHAR,
    titulaire_departement_code VARCHAR,
    ajoute_le TIMESTAMPTZ, modification_ajoutee_le TIMESTAMPTZ
)
"""

_AO = """
CREATE TABLE appels_doffres (
    uid VARCHAR, id VARCHAR, "sourceDataset" VARCHAR, "urlAvis" VARCHAR,
    objet VARCHAR, "lotId" VARCHAR, "lotIntitule" VARCHAR,
    acheteur_id VARCHAR, acheteur_nom VARCHAR,
    acheteur_departement_code VARCHAR, "lieuExecution_code" VARCHAR,
    "codeCPV" VARCHAR, "dateLimiteReponse" DATE, "montantEstime" DOUBLE,
    "datePublicationInitiale" DATE,
    ajoute_le TIMESTAMPTZ, modification_ajoutee_le TIMESTAMPTZ
)
"""


def inserer_attribution(
    con,
    uid,
    ajoute_le,
    modification_ajoutee_le=None,
    montant=100.0,
    titulaire=("T1", "Titulaire", "35"),
    date_notification="2026-11-30",
):
    con.execute(
        "INSERT INTO attributions VALUES (?, ?, '123', 'Acheteur', '75', NULL, "
        "?, CAST(? AS DATE), ?, ?, ?, CAST(? AS TIMESTAMPTZ), "
        "CAST(? AS TIMESTAMPTZ))",
        [
            uid,
            f"Objet {uid}",
            montant,
            date_notification,
            *titulaire,
            ajoute_le,
            modification_ajoutee_le,
        ],
    )


def _inserer_ao(con, uid, ajoute_le, modification_ajoutee_le=None):
    source, ident, lot = uid.split("_")
    con.execute(
        "INSERT INTO appels_doffres VALUES (?, ?, ?, 'https://boamp.fr/x', ?, ?, "
        "?, '123', 'Acheteur', '75', NULL, '71600000', DATE '2026-12-20', "
        "1000.0, DATE '2026-12-01', CAST(? AS TIMESTAMPTZ), "
        "CAST(? AS TIMESTAMPTZ))",
        [
            uid,
            ident,
            source,
            f"Objet {uid}",
            lot,
            f"Lot {lot}",
            ajoute_le,
            modification_ajoutee_le,
        ],
    )


@pytest.fixture
def con_alertes(monkeypatch):
    from src import db

    con = duckdb.connect(":memory:")
    con.execute(_ATTRIBUTIONS)
    con.execute(_AO)
    dans_fenetre = "2026-12-01T12:00:00+00:00"
    avant = "2026-11-20T12:00:00+00:00"
    inserer_attribution(
        con, "A", dans_fenetre, montant=500, titulaire=("TZ", "Zeta", "35")
    )
    inserer_attribution(
        con, "A", dans_fenetre, montant=500, titulaire=("TA", "Alpha", "29")
    )
    inserer_attribution(con, "B", avant, "2026-12-01T13:00:00+00:00", montant=200)
    inserer_attribution(con, "C", avant, "2026-11-25T12:00:00+00:00")
    inserer_attribution(con, "D", MAX_HORODATAGE)
    inserer_attribution(con, "E", "2026-12-01T14:00:00+00:00", montant=50)
    _inserer_ao(con, "S_1_1", dans_fenetre)
    _inserer_ao(con, "S_2_1", avant, "2026-12-01T13:00:00+00:00")
    monkeypatch.setattr(db, "conn", con)
    yield con
    con.close()


@pytest.fixture
def users_db_path(monkeypatch, tmp_path):
    from src.auth.db import reset_conn_for_tests

    db_path = tmp_path / "users.test.sqlite"
    monkeypatch.setenv("USERS_DB_PATH", str(db_path))
    reset_conn_for_tests()
    yield db_path
    reset_conn_for_tests()
