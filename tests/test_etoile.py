"""Tests sur les vraies données : le schéma en étoile est cohérent et les indicateurs aussi.

Ces tests reconstruisent l'étoile depuis data/raw (quelques secondes).
"""
import pytest

from dynproject import etl, indicateurs
from dynproject.chargement import Etoile


@pytest.fixture(scope="module")
def construit():
    tables, controles = etl.construire_etoile()
    return tables, controles


@pytest.fixture(scope="module")
def etoile(construit):
    import pandas as pd
    t = construit[0]
    ventes = t["fait_ventes_stock"].copy()
    diffusions = t["fait_diffusions"].copy()
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])
    return Etoile(ventes=ventes, diffusions=diffusions, produits=t["dim_produit"])


def test_tous_les_controles_d_integrite_passent(construit):
    _, controles = construit
    echecs = [k for k, ok in controles.items() if not ok]
    assert not echecs, echecs


def test_volumetrie(construit):
    tables, _ = construit
    assert len(tables["fait_ventes_stock"]) == 26100   # 100 produits x 261 semaines
    assert len(tables["fait_diffusions"]) == 751       # 749 TG + 2 vitrine


def test_avec_plus_sans_egale_total(etoile):
    detail, _, _ = indicateurs.ventes_par_periode(etoile, "mois", 12)
    assert (detail["qte_vendue_avec_diffusion"] + detail["qte_vendue_sans_diffusion"]
            == detail["qte_vendue_total"]).all()


def test_mois_et_semaines_coherents_avec_la_synthese(etoile):
    """La vue hebdo et la synthèse portent sur les mêmes 52 semaines : mêmes chiffres."""
    detail, _, codes = indicateurs.ventes_par_periode(etoile, "semaine", 52)
    tableau, s = indicateurs.synthese_diffusion_par_produit(etoile, 52)
    assert len(codes) == s["nb_produits"] == len(tableau)
    assert detail["ca_ttc_avec_diffusion"].sum() == pytest.approx(s["ca_pendant_diffusion"], abs=1)


def test_reference_sans_ecran_positive(etoile):
    serie, bandes = indicateurs.serie_hebdo_produit(etoile, "PARA0013", 52)
    assert bandes, "PARA0013 doit avoir des diffusions sur la dernière année"
    assert (serie.loc[serie["statut"] == "diffusee", "reference"] > 0).all()


def test_fiche_produit_coherente(etoile):
    fiche = indicateurs.fiche_produit(etoile, "PARA0013", 52)
    k, mois = fiche["kpi"], fiche["mois"]
    # le mensuel est un regroupement de la même série : mêmes totaux
    assert mois["qte_vendue_total"].sum() == k["qte_vendue"]
    assert (mois["qte_vendue_avec_diffusion"] + mois["qte_vendue_sans_diffusion"] == mois["qte_vendue_total"]).all()
    assert mois["nb_semaines"].sum() == 52
    # PARA0013 : 3 diffusions TG + 2 vitrine sur la dernière année
    assert k["nb_diffusions"] == len(fiche["diffusions"]) == 5


def test_rupture_exclue_de_l_ecart_corrige(etoile):
    """PARA0028 est diffusé une semaine en rupture : elle ne doit pas compter dans l'écart corrigé."""
    k = indicateurs.fiche_produit(etoile, "PARA0028", 52)["kpi"]
    assert k["nb_semaines_diffusion_en_rupture"] == 1
    assert k["ecart_reference_%"] > 0
