from src.datasets import APPELS_DOFFRES, ATTRIBUTIONS, JEUX, compteur, jeu_depuis_cle


def test_jeu_depuis_cle():
    assert jeu_depuis_cle("appels-doffres") is APPELS_DOFFRES
    assert (
        jeu_depuis_cle(None) is ATTRIBUTIONS and jeu_depuis_cle("xxx") is ATTRIBUTIONS
    )


def test_jeux_indexes_par_cle():
    assert JEUX == {"attributions": ATTRIBUTIONS, "appels-doffres": APPELS_DOFFRES}


def test_compteur():
    assert compteur(APPELS_DOFFRES, 1, 2) == "1 appel d'offres (2 lignes et lots)"
    assert compteur(ATTRIBUTIONS, 3, 4) == "3 marchés (4 lignes)"
    assert compteur(ATTRIBUTIONS, 1, 1) == "1 marché (1 ligne)"
    assert compteur(ATTRIBUTIONS, 0, 0) == "0 marché (0 ligne)"


def test_schema_et_colonne_virtuelle_par_jeu():
    assert "urlAvis" in APPELS_DOFFRES.schema
    assert "titulaire_nom" not in APPELS_DOFFRES.schema
    assert "objet_normalise" not in APPELS_DOFFRES.schema
    assert ATTRIBUTIONS.data_schema["marche"]["title"] == "Marché"
    assert APPELS_DOFFRES.data_schema["marche"]["title"] == "Avis"
    assert (
        APPELS_DOFFRES.data_schema["marche"]["description"]
        == "Lien vers l'avis officiel (BOAMP ou JOUE)."
    )
