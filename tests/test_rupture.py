"""Tests du risque de rupture (rupture.py) : règles de la simulation et résultats sur les vraies données (PH02)."""
import numpy as np
import pandas as pd
import pytest

from dynproject import etl, rupture
from dynproject.chargement import etoile_depuis_tables

DATE = pd.Timestamp("2026-01-05")
SANS_COMMANDE = pd.DataFrame(columns=["qte_commandee", "date_reception_prevue"])
FIABLE = {"taux_perte": 0.0, "retards": np.array([0])}


def simuler(stock0, demande_jour=10.0, sigma=5.0, commandes=SANS_COMMANDE, **kw):
    moy = np.full(rupture.JOURS_SIMULES, demande_jour)
    return rupture.simuler_produit(stock0, moy, sigma, commandes, FIABLE, DATE, 2000,
                                   np.random.default_rng(0), **kw)


# ---------- Simulation, sur des cas construits à la main ----------
def test_la_proba_ne_baisse_jamais_quand_l_horizon_s_allonge():
    probas, _ = simuler(stock0=200)
    valeurs = [probas[h] for h in rupture.HORIZONS]
    assert valeurs == sorted(valeurs)


def test_stock_enorme_aucun_risque():
    probas, j_med = simuler(stock0=1_000_000)
    assert all(p == 0 for p in probas.values()) and np.isinf(j_med)


def test_stock_minuscule_rupture_quasi_certaine():
    probas, j_med = simuler(stock0=1)
    assert probas[15] > 0.99 and j_med <= 2


def test_une_livraison_attendue_reduit_le_risque():
    cmd = pd.DataFrame({"qte_commandee": [500], "date_reception_prevue": [DATE + pd.Timedelta(days=10)]})
    sans, _ = simuler(stock0=150)
    avec, _ = simuler(stock0=150, commandes=cmd)
    assert avec[30] < sans[30]


def test_le_reappro_habituel_reduit_le_risque():
    sans, _ = simuler(stock0=150)
    avec, _ = simuler(stock0=150, regle=(3.0, 6.0), delai_j=7, colis=12)
    assert avec[60] < sans[60]


def test_niveaux_de_risque():
    assert rupture.niveau_risque(0.5) == "probable"
    assert rupture.niveau_risque(0.2) == "à surveiller"
    assert rupture.niveau_risque(0.19) == "faible"


# ---------- Vraies données ----------
@pytest.fixture(scope="module")
def donnees():
    """PH02 : la pharmacie standard qui a des produits en rupture la dernière semaine."""
    return rupture.charger_donnees(etoile_depuis_tables(etl.construire_etoile()[0], "PH02"))


@pytest.fixture(scope="module")
def calcul(donnees):
    return rupture.calculer_risques(donnees, n_sim=200)


def test_les_produits_deja_en_rupture_sont_exclus(donnees, calcul):
    res, tuiles = calcul
    v = donnees.ventes
    derniere = v[v["semaine"] == v["semaine"].max()]
    en_rupture = set(derniere.loc[derniere["stock_fin"] <= 0, "code_produit"])
    assert en_rupture, "PH02 a des produits en rupture la dernière semaine"
    assert not en_rupture & set(res["code_produit"])
    assert tuiles["ruptures_actuelles"] == len(en_rupture)
    assert len(res) + len(en_rupture) == v["code_produit"].nunique()
    assert (res["stock_actuel"] > 0).all()


def test_probas_valides_et_croissantes(calcul):
    res, _ = calcul
    p = res[[f"proba_rupture_{h}j" for h in rupture.HORIZONS]]
    assert ((p >= 0) & (p <= 1)).all().all()
    assert (p.diff(axis=1).iloc[:, 1:] >= 0).all().all()


def test_compteurs_des_tuiles_coherents_avec_le_detail(calcul):
    res, tuiles = calcul
    for h in rupture.HORIZONS:
        assert tuiles[f"rupture_probable_{h}j"] == (res[f"risque_{h}j"] == "probable").sum()
        assert tuiles[f"a_surveiller_{h}j"] == (res[f"risque_{h}j"] == "à surveiller").sum()


def test_methode_ml_refuse_un_historique_trop_court(donnees):
    with pytest.raises(ValueError, match="historique trop court"):
        rupture.calculer_risques(donnees.avant(pd.Timestamp("2023-01-02")), n_sim=10, methode="ml")


def test_methode_inconnue(donnees):
    with pytest.raises(ValueError):
        rupture.calculer_risques(donnees, n_sim=10, methode="magique")


def test_selection_tuile(calcul):
    res, _ = calcul
    top = rupture.selection_tuile(res, 30, 3)
    assert len(top) == 3
    assert top["proba_rupture_30j"].is_monotonic_decreasing
    with pytest.raises(ValueError):
        rupture.selection_tuile(res, 45)
