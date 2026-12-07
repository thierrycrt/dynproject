"""Tests sur les vraies données 3 pharmacies :
  - le schéma en étoile est cohérent (contrôles d'intégrité) ;
  - les pharmacies standard ont des chiffres plausibles (ruptures rares, effet des têtes de gondole) ;
  - la pharmacie test PH03 donne exactement les valeurs attendues (simulation/attendus_ph03.py) ;
  - les analyses, lancées sur UNE pharmacie, sont cohérentes entre elles (produit, emplacement, parc)
    et retrouvent les chiffres connus de PH03 (+100 % en tête de gondole).

L'étoile est reconstruite depuis data/raw/3PH_historique5ans (~15 s) : pas besoin d'avoir lancé build_star.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dynproject import etl
from dynproject.chargement import etoile_depuis_tables
from dynproject.emplacement import fiche_emplacement
from dynproject.parc import performance_parc
from dynproject.produit import fiche_produit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "simulation"))
import attendus_ph03 as att  # noqa: E402


@pytest.fixture(scope="module")
def construit():
    return etl.construire_etoile()


@pytest.fixture(scope="module")
def t(construit):
    return construit[0]


def ph(df, code="PH03"):
    return df[df["code_pharmacie"] == code]


# ---------------- intégrité et volumétrie ----------------
def test_tous_les_controles_passent(construit):
    echecs = [k for k, ok in construit[1].items() if not ok]
    assert not echecs, echecs


def test_volumetrie(t):
    assert len(t["dim_produit"]) == 200
    assert len(t["dim_pharmacie"]) == 3
    assert len(t["fait_ventes_stock"]) == 3 * 150 * 261
    assert t["dim_assortiment"]["code_produit"].nunique() <= 200


# ---------------- pharmacies standard : cohérence pour la présentation ----------------
@pytest.mark.parametrize("code", ["PH01", "PH02"])
def test_standard_ruptures_rares_mais_presentes(t, code):
    vs = ph(t["fait_ventes_stock"], code)
    assert 0.005 < vs["rupture"].mean() < 0.05            # entre 0,5 % et 5 % des semaines produit
    assert vs["ventes_perdues"].sum() / vs["demande"].sum() < 0.03


@pytest.mark.parametrize("code", ["PH01", "PH02"])
def test_standard_tete_de_gondole_fait_vendre_plus(t, code):
    """Effet TG non marqué dans les ventes, mais retrouvable : demande des semaines diffusées
    > demande des 4 semaines précédentes du même produit."""
    vs = ph(t["fait_ventes_stock"], code).set_index(["code_produit", "semaine"])["demande"]
    d = ph(t["fait_diffusions"], code)
    d = d[d["date_debut"] >= d["date_debut"].min() + pd.Timedelta(weeks=4)]   # 4 semaines d'historique avant
    pendant = avant = 0
    for r in d.itertuples():
        sem = [r.date_debut + pd.Timedelta(weeks=k) for k in range(r.nb_semaines)]
        prec = [r.date_debut - pd.Timedelta(weeks=k) for k in range(1, 5)]
        pendant += vs.reindex([(r.code_produit, s) for s in sem]).mean()
        avant += vs.reindex([(r.code_produit, s) for s in prec]).mean()
    assert 1.2 < pendant / avant < 2.0


# ---------------- PH03 : valeurs attendues par formule ----------------
@pytest.fixture(scope="module")
def attendus(t):
    tva = t["dim_produit"].set_index("code_produit")["taux_tva"].iloc[:att.NB_PRODUITS]
    return att.attendus_par_annee(tva).set_index("annee")


def test_ph03_par_annee(t, attendus):
    tk, lv = ph(t["fait_tickets"]), ph(t["fait_lignes_vente"])
    obs = pd.DataFrame({
        "jours_ouverts": tk.groupby(tk["date"].dt.year)["date"].nunique(),
        "nb_tickets": tk.groupby(tk["date"].dt.year).size(),
        "nb_lignes": lv.groupby(lv["date"].dt.year).size(),
        "nb_articles": lv.groupby(lv["date"].dt.year)["quantite"].sum(),
        "ca_ttc": lv.groupby(lv["date"].dt.year)["montant_ttc"].sum().round(2)})
    for col in obs.columns:
        assert np.allclose(obs[col], attendus.loc[obs.index, col]), col


def test_ph03_jour_type(t):
    tk = ph(t["fait_tickets"])
    j = tk[tk["date"] == "2022-06-14"]                     # un mardi sans TG ni rupture
    assert len(j) == 150 and j["montant_ttc"].sum() == 6000 and (j["nb_articles"] == 4).all()
    assert j["date_heure"].min().strftime("%H:%M") == "09:00" and j["date_heure"].max().strftime("%H:%M") == "18:56"


def test_ph03_ventes_hebdo_par_produit(t):
    vs = ph(t["fait_ventes_stock"])
    tg = set(map(tuple, ph(t["fait_diffusions"])[["code_produit", "date_debut"]].to_numpy()))
    attendu = [48 if (p, s) in tg else (0 if (p, s) == (att.PROD_RUPTURE, att.SEMAINE_RUPTURE) else 24)
               for p, s in zip(vs["code_produit"], vs["semaine"])]
    assert (vs["qte_vendue"].to_numpy() == np.array(attendu)).all()


def test_ph03_diffusions(t):
    d = ph(t["fait_diffusions"])
    assert set(d["date_debut"]) == set(att.semaines_tg())
    assert (d.groupby("date_debut").size() == 10).all() and (d["nb_semaines"] == 1).all()


def test_ph03_rupture_unique(t):
    vs, mq = ph(t["fait_ventes_stock"]), ph(t["fait_manquants"])
    r = vs[vs["rupture"] == 1]
    assert len(r) == 1 and r.iloc[0]["code_produit"] == att.PROD_RUPTURE and r.iloc[0]["semaine"] == att.SEMAINE_RUPTURE
    assert mq["quantite_non_servie"].sum() == 24 and len(mq) == 6


def test_ph03_commandes_receptions(t):
    vs, cmd, rec = ph(t["fait_ventes_stock"]), ph(t["fait_commandes"]), ph(t["fait_receptions"])
    assert (vs["qte_commandee"] == vs["qte_vendue"]).all()          # commande du samedi = ventes de la semaine
    assert (cmd.groupby("semaine_commande")["num_commande"].nunique() == 8).all()   # 1 commande / fournisseur
    retards = rec[rec["retard_sem"] > 0]
    assert len(retards) == 2 and set(retards["code_produit"]) == {att.PROD_RUPTURE}


def test_ph03_stock_regulier(t):
    vs = ph(t["fait_ventes_stock"])
    assert set(vs["stock_fin"].unique()) <= {0, 24, 48, 72}
    s = vs[vs["semaine"] == "2022-06-27"]                  # semaine nominale (3 sem. après la TG de juin)
    assert (s["stock_fin"] == 24).all() and s["valeur_stock_ht"].sum() == 18000


# ---------------- analyses sur une pharmacie ----------------
@pytest.fixture(scope="module")
def etoiles(t):
    return {p: etoile_depuis_tables(t, p) for p in ["PH01", "PH02", "PH03"]}


def test_etoile_ne_contient_que_sa_pharmacie(t, etoiles):
    for p, e in etoiles.items():
        assert len(e.produits) == 150 and len(e.emplacements) == 10
        assert len(e.ventes) == 150 * 261
        assert e.ventes["ca_ttc"].sum() == pytest.approx(ph(t["fait_lignes_vente"], p)["montant_ttc"].sum(), abs=1)
        assert len(e.commandes) == len(ph(t["fait_commandes"], p))
    assert etoiles["PH01"].suffixe == "PH01_Pharmacie_du_Centre"
    assert etoiles["PH03"].libelle == "PH03 · Pharmacie Test"


def test_pharmacie_inconnue(t):
    with pytest.raises(KeyError):
        etoile_depuis_tables(t, "PH99")


@pytest.mark.parametrize("code", ["PH01", "PH02", "PH03"])
def test_fiche_produit_coherente(etoiles, code):
    e = etoiles[code]
    f = fiche_produit(e, e.produit_le_plus_diffuse(), 52)
    assert f["mois"]["qte_vendue_total"].sum() == f["kpi"]["qte_vendue"]
    assert f["mois"]["nb_semaines"].sum() == 52
    assert f["kpi"]["nb_diffusions"] == f["kpi"]["nb_diffusions_tg"]          # pas de vitrine


@pytest.mark.parametrize("code", ["PH01", "PH02", "PH03"])
def test_emplacement_egal_somme_de_ses_produits(etoiles, code):
    f = fiche_emplacement(etoiles[code], "TG10", 52)
    assert f["par_produit"]["qte_vendue"].sum() == f["kpi"]["qte_vendue"]
    assert f["kpi"]["nb_semaines_occupees"] <= f["kpi"]["nb_semaines_produit"]


@pytest.mark.parametrize("code", ["PH01", "PH02", "PH03"])
def test_parc_somme_des_ecrans_egale_total(etoiles, code):
    p = performance_parc(etoiles[code], 52)
    total = p["kpi"]["ca_additionnel"]
    assert p["par_emplacement"]["ca_additionnel"].sum() == pytest.approx(total, abs=1)
    assert p["mensuel"].values.sum() == pytest.approx(total, abs=1)
    assert len(p["par_emplacement"]) == 10


def test_ph03_analyses_retrouvent_plus_100_pour_cent(etoiles):
    """PH03 : un produit en tête de gondole vend exactement le double -> les analyses doivent afficher +100 %."""
    e = etoiles["PH03"]
    k = fiche_produit(e, "PARA0060", 52)["kpi"]
    assert k["ecart_brut_%"] == 100 and k["qte_moy_sem_diffusion"] == 48.0 and k["qte_moy_sem_hors_diffusion"] == 24.0
    for tg in e.emplacements["id_emplacement"]:
        f = fiche_emplacement(e, tg, 52)
        assert f["kpi"]["nb_diffusions"] == 12                    # 1 diffusion par mois sur 52 semaines
        assert (f["par_produit"]["ecart_brut_%"].dropna() == 100).all()


def test_base_sqlite_relue_a_l_identique(construit, tmp_path):
    """Les tables écrites dans la base SQLite se relisent avec les mêmes valeurs ; SQL utilisable."""
    from dynproject.chargement import charger_etoile, lire_table, requete
    tables = construit[0]
    etl.exporter(tables, tmp_path)
    assert (tmp_path / "dynamics.db").exists()
    for nom in ["dim_produit", "fait_commandes", "fait_tickets"]:
        relu = lire_table(nom, tmp_path)
        assert relu.shape == tables[nom].shape and list(relu.columns) == list(tables[nom].columns)
    assert len(lire_table("fait_ventes_stock", tmp_path, "PH02")) == 150 * 261
    e = charger_etoile("PH02", tmp_path)
    assert e.ventes["semaine"].dtype.kind == "M"
    assert len(e.commandes) == (tables["fait_commandes"]["code_pharmacie"] == "PH02").sum()
    n = requete("SELECT COUNT(*) AS n FROM fait_ventes_stock WHERE code_pharmacie = :ph", tmp_path, ph="PH03")
    assert n["n"].iat[0] == 150 * 261
