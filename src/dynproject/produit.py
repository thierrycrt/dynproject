"""Indicateurs d'un produit : tout ce qu'affiche la fiche produit (scripts/moy_ventes_produit.py).

Point d'entrée : fiche_produit(etoile, code). Les autres fonctions en sont les étapes ;
emplacement.py réutilise serie_hebdo_produit() et diffusions_produit() pour que les chiffres
d'un produit soient les mêmes sur toutes les pages.
"""
import numpy as np
import pandas as pd

from . import config
from .chargement import Etoile
from .diffusions import SEMAINE, blocs_consecutifs, semaines_en_diffusion, statut_semaines
from .reference import reference_sans_ecran


def _semaines_diffusees(etoile: Etoile, code: str) -> set:
    """Les semaines où le produit est diffusé (calculées une seule fois par produit)."""
    return etoile.memo(("semaines_diffusees", code),
                       lambda: set(semaines_en_diffusion(etoile.diffusions_produit(code))["semaine"]))


def serie_hebdo_produit(etoile: Etoile, code: str, nb: int = 52,
                        nb_apres: int = config.SEMAINES_APRES_DIFFUSION):
    """Les nb dernières semaines du produit, avec le statut de chaque semaine et la référence sans écran.

    Rend (serie, bandes) :
      serie  : 1 ligne par semaine (colonnes de fait_ventes_stock + statut + reference) ;
      bandes : 1 dict par bloc de semaines diffusées consécutives {debut, fin, pct}.
    """
    histo = etoile.historique(code)
    fin = histo.index.max()
    debut = fin - (nb - 1) * SEMAINE
    serie = histo.loc[debut:fin].copy()

    diffusees = _semaines_diffusees(etoile, code)
    serie["statut"] = statut_semaines(serie.index, diffusees, nb_apres)
    serie["reference"] = pd.Series(dtype="float64")

    bandes = []
    for bloc in blocs_consecutifs(s for s in diffusees if debut <= s <= fin):
        # arrondi à 0,1 ici, une seule fois : toutes les pages repartent de ces valeurs arrondies
        serie.loc[bloc, "reference"] = [round(r, 1) for r in reference_sans_ecran(histo, bloc)]
        vendu, ref = serie.loc[bloc, "qte_vendue"].sum(), serie.loc[bloc, "reference"].sum()
        bandes.append({"debut": bloc[0], "fin": bloc[-1],
                       "pct": round((vendu / ref - 1) * 100) if ref > 0 else None})
    return serie, bandes


def diffusions_produit(etoile: Etoile, code: str, serie: pd.DataFrame) -> pd.DataFrame:
    """1 ligne par diffusion du produit commençant dans la période de `serie`.

    Pour chaque diffusion : emplacement, campagne, ventes de ses semaines, référence, écart %,
    et si une promo ou une rupture tombe pendant la diffusion.
    """
    d = etoile.diffusions_produit(code)
    d = d[d["date_debut"].between(serie.index.min(), serie.index.max())]
    d = d.merge(etoile.emplacements[["id_emplacement", "type_emplacement", "libelle"]]
                .rename(columns={"libelle": "emplacement"}), on="id_emplacement", how="left")
    # Lecture directe dans des tableaux numpy (bien plus rapide qu'un reindex pandas par diffusion).
    # Une semaine absente de la série (après sa fin) est simplement ignorée, comme le faisait sum().
    position = {s: i for i, s in enumerate(serie.index)}
    col = {c: serie[c].to_numpy(dtype=float) for c in ["qte_vendue", "ca_ttc", "reference", "promo", "rupture"]}
    lignes = []
    for _, r in d.sort_values("date_debut").iterrows():
        semaines = [r["date_debut"] + k * SEMAINE for k in range(int(r["nb_semaines"]))]
        i = [position[s] for s in semaines if s in position]
        vendu, ref = col["qte_vendue"][i].sum(), np.nansum(col["reference"][i])
        lignes.append({
            "id_diffusion": r["id_diffusion"], "id_emplacement": r["id_emplacement"],
            "date_debut": r["date_debut"], "date_fin": r["date_fin"], "nb_semaines": int(r["nb_semaines"]),
            "type_emplacement": r["type_emplacement"], "emplacement": r["emplacement"], "campagne": r["campagne"],
            "qte_vendue": int(vendu), "ca_ttc": round(float(col["ca_ttc"][i].sum()), 2),
            "reference": round(float(ref), 1) if ref > 0 else None,
            "ecart_%": round((vendu / ref - 1) * 100) if ref > 0 else None,
            "promo": bool((col["promo"][i] == 1).any()), "rupture": bool((col["rupture"][i] == 1).any()),
        })
    return pd.DataFrame(lignes)


def ventes_mensuelles_produit(serie: pd.DataFrame) -> pd.DataFrame:
    """La série hebdo regroupée par mois, avec / sans diffusion.

    Une semaine est rattachée au mois de son lundi. Le premier et le dernier mois de la fenêtre
    peuvent être incomplets (colonne `partiel`).
    """
    s = serie.assign(mois=serie.index.to_period("M"), diffuse=serie["statut"].eq("diffusee"))
    m = s.groupby("mois").agg(nb_semaines=("qte_vendue", "size"), nb_semaines_diffusion=("diffuse", "sum"),
                              qte_vendue_total=("qte_vendue", "sum"), ca_ttc_total=("ca_ttc", "sum"))
    m["qte_vendue_avec_diffusion"] = s[s["diffuse"]].groupby("mois")["qte_vendue"].sum()
    m = m.fillna({"qte_vendue_avec_diffusion": 0}).astype({"qte_vendue_avec_diffusion": int,
                                                           "nb_semaines_diffusion": int})
    m["qte_vendue_sans_diffusion"] = m["qte_vendue_total"] - m["qte_vendue_avec_diffusion"]
    m["ca_ttc_total"] = m["ca_ttc_total"].round(2)
    debut, fin = serie.index.min(), serie.index.max()
    m["partiel"] = False
    if (debut - SEMAINE).to_period("M") == debut.to_period("M"):   # la semaine d'avant est dans le même mois
        m.loc[m.index.min(), "partiel"] = True
    if (fin + SEMAINE).to_period("M") == fin.to_period("M"):       # la semaine d'après aussi
        m.loc[m.index.max(), "partiel"] = True
    return m.reset_index()


def kpi_produit(serie: pd.DataFrame, diffusions: pd.DataFrame) -> dict:
    """Indicateurs clés du produit sur la période.

    Écart brut    : ventes hebdo moyennes en diffusion / hors diffusion - 1 (saisons mélangées).
    Écart corrigé : ventes / référence sans écran - 1 sur les semaines diffusées SANS rupture
                    (une semaine en rupture ne peut pas mesurer l'effet de l'écran : rien à vendre).
    """
    diff = serie["statut"].eq("diffusee")
    ok = diff & serie["rupture"].eq(0)
    ref = serie.loc[ok, "reference"].sum()
    moy_diff = serie.loc[diff, "qte_vendue"].mean() if diff.any() else None
    moy_hors = serie.loc[serie["statut"].eq("hors"), "qte_vendue"].mean()
    if diffusions.empty:
        nb_tg = nb_vitrine = 0
    else:
        nb_tg = int((diffusions["type_emplacement"] == "Tête de gondole").sum())
        nb_vitrine = int((diffusions["type_emplacement"] == "Vitrine").sum())
    return {
        "qte_vendue": int(serie["qte_vendue"].sum()),
        "ca_ttc": round(float(serie["ca_ttc"].sum()), 2),
        "nb_diffusions": len(diffusions), "nb_diffusions_tg": nb_tg, "nb_diffusions_vitrine": nb_vitrine,
        "nb_semaines_diffusion": int(diff.sum()),
        "ca_pendant_diffusion": round(float(serie.loc[diff, "ca_ttc"].sum()), 2),
        "qte_moy_sem_diffusion": None if moy_diff is None else round(float(moy_diff), 1),
        "qte_moy_sem_hors_diffusion": None if pd.isna(moy_hors) else round(float(moy_hors), 1),
        "ecart_brut_%": None if moy_diff is None or not moy_hors else round((moy_diff / moy_hors - 1) * 100),
        "ecart_reference_%": round((serie.loc[ok, "qte_vendue"].sum() / ref - 1) * 100) if ref > 0 else None,
        "nb_semaines_diffusion_en_rupture": int((diff & serie["rupture"].eq(1)).sum()),
        "nb_semaines_promo": int(serie["promo"].sum()),
        "promo_pendant_toutes_diffusions": bool(diff.any() and serie.loc[diff, "promo"].eq(1).all()),
        "nb_semaines_rupture": int(serie["rupture"].sum()),
        "ventes_perdues": int(serie["ventes_perdues"].sum()),
    }


def fiche_produit(etoile: Etoile, code: str, nb: int = 52,
                  nb_apres: int = config.SEMAINES_APRES_DIFFUSION) -> dict:
    """Tout ce qu'il faut pour la fiche d'un produit, calculé une seule fois."""
    serie, bandes = serie_hebdo_produit(etoile, code, nb, nb_apres)
    diffusions = diffusions_produit(etoile, code, serie)
    p = etoile.produit(code)
    return {
        "code": code,
        "produit": {"libelle": p["libelle"], "categorie": p["categorie"], "marque": p["marque"],
                    "fournisseur": p["code_fournisseur"], "prix_vente_ttc": float(p["prix_vente_ttc"])},
        "serie": serie, "bandes": bandes, "diffusions": diffusions,
        "mois": ventes_mensuelles_produit(serie), "kpi": kpi_produit(serie, diffusions), "nb_apres": nb_apres,
    }
