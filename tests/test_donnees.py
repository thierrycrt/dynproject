"""Tests sur les vraies données v2 : le schéma est cohérent et les trois niveaux d'analyse
(produit, emplacement, parc) donnent les mêmes chiffres.

L'étoile est reconstruite depuis data/raw (quelques secondes) : pas besoin d'avoir lancé build_star.
"""
import pandas as pd
import pytest

from dynproject import etl
from dynproject.chargement import Etoile
from dynproject.emplacement import fiche_emplacement
from dynproject.parc import performance_parc
from dynproject.produit import fiche_produit


@pytest.fixture(scope="module")
def construit():
    return etl.construire_etoile()


@pytest.fixture(scope="module")
def etoile(construit):
    t = construit[0]
    ventes, diffusions = t["fait_ventes_stock"].copy(), t["fait_diffusions"].copy()
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])
    diffusions["date_fin"] = pd.to_datetime(diffusions["date_fin"])
    return Etoile(ventes=ventes, diffusions=diffusions, produits=t["dim_produit"], emplacements=t["dim_emplacement"])


def test_tous_les_controles_d_integrite_passent(construit):
    echecs = [k for k, ok in construit[1].items() if not ok]
    assert not echecs, echecs


def test_volumetrie_v2(construit):
    t = construit[0]
    assert len(t["dim_produit"]) == 200
    assert len(t["fait_ventes_stock"]) == 200 * 261
    assert (t["dim_emplacement"]["type_emplacement"] == "Tête de gondole").sum() == 8


def test_categories_sans_tg_jamais_diffusees(etoile):
    """Les produits des 5 TG retirées ne passent qu'en vitrine, jamais en tête de gondole."""
    avec_tg = set(etoile.emplacements["categorie"].dropna())
    tg = etoile.diffusions[etoile.diffusions["id_emplacement"] != "VIT01"]
    cats = tg["code_produit"].map(etoile.produits.set_index("code_produit")["categorie"])
    assert cats.isin(avec_tg).all()


def test_fiche_produit_coherente(etoile):
    f = fiche_produit(etoile, "PARA0013", 52)
    m = f["mois"]
    assert m["qte_vendue_total"].sum() == f["kpi"]["qte_vendue"]
    assert m["nb_semaines"].sum() == 52
    assert f["kpi"]["nb_diffusions"] == f["kpi"]["nb_diffusions_tg"] + f["kpi"]["nb_diffusions_vitrine"]


def test_emplacement_egal_somme_de_ses_produits(etoile):
    f = fiche_emplacement(etoile, "TG10", 52)
    assert f["par_produit"]["qte_vendue"].sum() == f["kpi"]["qte_vendue"]
    assert f["kpi"]["nb_semaines_occupees"] <= f["kpi"]["nb_semaines_produit"]


def test_vitrine_egale_fiche_produit(etoile):
    """Les ventes de la vitrine sont celles des semaines vitrine de la fiche du lait solaire."""
    vit = fiche_emplacement(etoile, "VIT01", 52)
    d = fiche_produit(etoile, "PARA0013", 52)["diffusions"]
    assert vit["kpi"]["qte_vendue"] == d.loc[d["type_emplacement"] == "Vitrine", "qte_vendue"].sum()


def test_parc_somme_des_ecrans_egale_total(etoile):
    p = performance_parc(etoile, 52)
    total = p["kpi"]["ca_additionnel"]
    assert p["par_emplacement"]["ca_additionnel"].sum() == pytest.approx(total, abs=1)
    assert p["mensuel"].values.sum() == pytest.approx(total, abs=1)
