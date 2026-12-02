"""Calculs métier : ventes avec et sans diffusion, référence sans écran.

Ces fonctions sont la « source de vérité » des chiffres du projet : les scripts,
l'interface et l'agent IA les appellent, aucun ne refait le calcul de son côté.
"""
import pandas as pd

from . import config
from .chargement import Etoile
from .transformations import (SEMAINE, blocs_consecutifs, filtrer_periode, marquer_diffusion,
                              semaines_en_diffusion, statut_semaines)

AN = config.SEMAINES_PAR_AN * SEMAINE

PREFIXES_MESURES = ["qte_vendue", "ca_ttc", "nb_semaines"]


# ---------- 1. Synthèse annuelle par produit diffusé ----------
def synthese_diffusion_par_produit(etoile: Etoile, nb_semaines: int = 52):
    """Pour chaque produit diffusé sur les nb_semaines dernières semaines :
    ventes et CA sur la période, pendant les diffusions, moyennes hebdo avec / sans, écart %.

    Retourne (tableau par produit, dict de synthèse globale).
    """
    v, texte = filtrer_periode(etoile.ventes, "semaine", nb_semaines)
    v = marquer_diffusion(v, etoile.diffusions)
    codes = v.loc[v["diffuse"], "code_produit"].unique()
    v = v[v["code_produit"].isin(codes)]

    annee = v.groupby("code_produit").agg(
        nb_semaines_diffusion=("diffuse", "sum"),
        qte_vendue_annee=("qte_vendue", "sum"),
        ca_ttc_annee=("ca_ttc", "sum"))
    pendant = v[v["diffuse"]].groupby("code_produit").agg(
        qte_vendue_pendant_diffusion=("qte_vendue", "sum"),
        ca_ttc_pendant_diffusion=("ca_ttc", "sum"),
        qte_moy_sem_diffusion=("qte_vendue", "mean"))
    hors = v[~v["diffuse"]].groupby("code_produit").agg(qte_moy_sem_hors_diffusion=("qte_vendue", "mean"))

    t = (annee.join(pendant).join(hors).reset_index()
         .merge(etoile.produits[["code_produit", "libelle", "categorie", "marque"]], on="code_produit"))
    t["ecart_%"] = (t["qte_moy_sem_diffusion"] / t["qte_moy_sem_hors_diffusion"] - 1) * 100
    t = t[["code_produit", "libelle", "categorie", "marque", "nb_semaines_diffusion",
           "qte_vendue_annee", "ca_ttc_annee", "qte_vendue_pendant_diffusion", "ca_ttc_pendant_diffusion",
           "qte_moy_sem_diffusion", "qte_moy_sem_hors_diffusion", "ecart_%"]]
    t = t.sort_values("ca_ttc_annee", ascending=False).round(1).reset_index(drop=True)

    synthese = {
        "periode": texte,
        "nb_diffusions": int(etoile.diffusions["date_debut"].between(v["semaine"].min(), v["semaine"].max()).sum()),
        "nb_produits": len(codes),
        "ca_produits_diffuses": float(v["ca_ttc"].sum()),
        "ca_magasin": float(filtrer_periode(etoile.ventes, "semaine", nb_semaines)[0]["ca_ttc"].sum()),
        "ca_pendant_diffusion": float(v.loc[v["diffuse"], "ca_ttc"].sum()),
        "qte_moy_diffusion": float(v.loc[v["diffuse"], "qte_vendue"].mean()),
        "qte_moy_hors_diffusion": float(v.loc[~v["diffuse"], "qte_vendue"].mean()),
    }
    return t, synthese


# ---------- 2. Ventes par période (mois ou semaine), avec / sans diffusion ----------
def ventes_par_periode(etoile: Etoile, granularite: str = "mois", nb: int = 12):
    """1 ligne = produit diffusé x période, colonnes <mesure>_avec_diffusion / _sans_diffusion / _total.

    Retourne (tableau détaillé, texte de la période, liste des codes diffusés).
    """
    v, texte = filtrer_periode(etoile.ventes, granularite, nb)
    v = marquer_diffusion(v, etoile.diffusions)
    codes = list(v.loc[v["diffuse"], "code_produit"].unique())
    v = v[v["code_produit"].isin(codes)]

    agg = (v.groupby(["code_produit", "periode", "diffuse"])
           .agg(qte_vendue=("qte_vendue", "sum"), ca_ttc=("ca_ttc", "sum"), nb_semaines=("semaine", "count"))
           .unstack("diffuse", fill_value=0))
    # Colonnes à plat : (qte_vendue, True) -> qte_vendue_avec_diffusion
    agg.columns = [f"{m}_{'avec' if d else 'sans'}_diffusion" for m, d in agg.columns]
    for m in PREFIXES_MESURES:  # au cas où une modalité n'existe jamais sur la période
        for s in ["avec", "sans"]:
            agg[f"{m}_{s}_diffusion"] = agg.get(f"{m}_{s}_diffusion", 0)
    for m in ["qte_vendue", "ca_ttc"]:
        agg[f"{m}_total"] = agg[f"{m}_avec_diffusion"] + agg[f"{m}_sans_diffusion"]

    detail = (agg.reset_index()
              .merge(etoile.produits[["code_produit", "libelle", "categorie"]], on="code_produit"))
    detail = detail[[
        "code_produit", "libelle", "categorie", "periode",
        "nb_semaines_sans_diffusion", "nb_semaines_avec_diffusion",
        "qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion", "qte_vendue_total",
        "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion", "ca_ttc_total"]]
    ca = ["ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion", "ca_ttc_total"]
    detail[ca] = detail[ca].round(2)
    return detail, texte, codes


def cumul_par_periode(detail: pd.DataFrame) -> pd.DataFrame:
    """Tous produits confondus, par période (pour le graphique global)."""
    return (detail.groupby("periode")[[
        "nb_semaines_avec_diffusion", "qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion",
        "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion"]].sum().reset_index())


# ---------- 3. Série hebdo d'un produit + référence sans écran ----------
def reference_sans_ecran(histo: pd.DataFrame, bloc: list) -> list:
    """Estimation des ventes qu'aurait eues le produit sans diffusion, pour chaque semaine du bloc.

    demande de la même semaine l'an dernier (lissée sur 3 semaines)
    x (demande des N semaines avant la diffusion cette année / les mêmes N semaines l'an dernier)

    On reprend la forme saisonnière de l'an dernier, recalée au niveau actuel.
    `demande` plutôt que `qte_vendue` : une rupture l'an dernier ne baisse pas la référence.
    histo : ventes du produit indexées par semaine, sur tout l'historique.
    """
    demande = histo["demande"]
    n = config.SEMAINES_AVANT_REFERENCE
    avant = [bloc[0] - k * SEMAINE for k in range(1, n + 1)]
    somme_avant = demande.reindex(avant).sum()
    somme_avant_n1 = demande.reindex([s - AN for s in avant]).sum()
    facteur = somme_avant / somme_avant_n1 if somme_avant_n1 > 0 else None

    refs = []
    for s in bloc:
        # lissage sur 3 semaines : sur les petits volumes une seule semaine peut valoir 0 par hasard
        n1 = demande.reindex([s - AN - SEMAINE, s - AN, s - AN + SEMAINE]).mean()
        if facteur is not None and pd.notna(n1) and n1 > 0:
            refs.append(float(n1 * facteur))
        else:  # pas d'historique exploitable : moyenne des semaines précédentes
            refs.append(float(somme_avant / n))
    return refs


def serie_hebdo_produit(etoile: Etoile, code: str, nb: int = 52,
                        nb_apres: int = config.SEMAINES_APRES_DIFFUSION):
    """Ventes hebdo d'un produit avec statut de chaque semaine et référence sans écran.

    Retourne (série par semaine, liste des bandes de diffusion avec leur écart %).
    """
    histo = etoile.ventes[etoile.ventes["code_produit"] == code].set_index("semaine").sort_index()
    if histo.empty:
        raise KeyError(f"Aucune vente pour le produit {code}")
    fin = histo.index.max()
    debut = fin - (nb - 1) * SEMAINE
    serie = histo.loc[debut:fin].copy()

    sem = semaines_en_diffusion(etoile.diffusions[etoile.diffusions["code_produit"] == code])
    diffusees = set(sem["semaine"])
    serie["statut"] = statut_semaines(serie.index, diffusees, nb_apres)
    serie["reference"] = pd.Series(dtype="float64")

    bandes = []
    for bloc in blocs_consecutifs(s for s in diffusees if debut <= s <= fin):
        refs = reference_sans_ecran(histo, bloc)
        serie.loc[bloc, "reference"] = [round(r, 1) for r in refs]
        vendu = serie.loc[bloc, "qte_vendue"].sum()
        ref = serie.loc[bloc, "reference"].sum()  # valeurs arrondies : mêmes chiffres partout
        pct = (vendu / ref - 1) * 100 if ref > 0 else None
        bandes.append({"debut": bloc[0], "fin": bloc[-1], "pct": None if pct is None else round(pct)})
    return serie, bandes


# ---------- 4. Fiche produit : indicateurs, diffusions, ventes mensuelles ----------
def diffusions_produit(etoile: Etoile, code: str, serie: pd.DataFrame) -> pd.DataFrame:
    """1 ligne par diffusion du produit sur la période de `serie` (série de serie_hebdo_produit).

    Pour chaque diffusion : emplacement, campagne, ventes de ses semaines, référence sans écran,
    écart %, et si une promo ou une rupture tombe pendant la diffusion.
    """
    d = etoile.diffusions[(etoile.diffusions["code_produit"] == code)
                          & etoile.diffusions["date_debut"].between(serie.index.min(), serie.index.max())]
    if etoile.emplacements is not None:
        d = d.merge(etoile.emplacements[["id_emplacement", "type_emplacement", "libelle"]]
                    .rename(columns={"libelle": "emplacement"}), on="id_emplacement", how="left")
    else:
        d = d.assign(type_emplacement=None, emplacement=d["id_emplacement"])

    lignes = []
    for _, r in d.sort_values("date_debut").iterrows():
        semaines = [r["date_debut"] + k * SEMAINE for k in range(int(r["nb_semaines"]))]
        s = serie.reindex(semaines)
        vendu = s["qte_vendue"].sum()
        ref = s["reference"].sum()
        lignes.append({
            "id_diffusion": r["id_diffusion"],
            "date_debut": r["date_debut"],
            "date_fin": r["date_debut"] + (int(r["nb_semaines"]) * 7 - 1) * pd.Timedelta(days=1),
            "nb_semaines": int(r["nb_semaines"]),
            "type_emplacement": r["type_emplacement"],
            "emplacement": r["emplacement"],
            "campagne": r["campagne"],
            "qte_vendue": int(vendu),
            "ca_ttc": round(float(s["ca_ttc"].sum()), 2),
            "reference": round(float(ref), 1) if ref > 0 else None,
            "ecart_%": round((vendu / ref - 1) * 100) if ref > 0 else None,
            "promo": bool(s["promo"].max() == 1),
            "rupture": bool(s["rupture"].max() == 1),
        })
    return pd.DataFrame(lignes)


def ventes_mensuelles_produit(serie: pd.DataFrame) -> pd.DataFrame:
    """Regroupe la série hebdo d'un produit par mois, avec / sans diffusion.

    Même fenêtre que le graphique hebdo : le premier et le dernier mois peuvent être
    incomplets (colonne `partiel`), une semaine étant rattachée au mois de son lundi.
    """
    s = serie.assign(mois=serie.index.to_period("M"), diffuse=serie["statut"].eq("diffusee"))
    m = s.groupby("mois").agg(
        nb_semaines=("qte_vendue", "size"),
        nb_semaines_diffusion=("diffuse", "sum"),
        qte_vendue_total=("qte_vendue", "sum"),
        ca_ttc_total=("ca_ttc", "sum"))
    m["qte_vendue_avec_diffusion"] = s[s["diffuse"]].groupby("mois")["qte_vendue"].sum()
    m["ca_ttc_avec_diffusion"] = s[s["diffuse"]].groupby("mois")["ca_ttc"].sum()
    m = m.fillna({"qte_vendue_avec_diffusion": 0, "ca_ttc_avec_diffusion": 0})
    m["qte_vendue_avec_diffusion"] = m["qte_vendue_avec_diffusion"].astype(int)
    m["nb_semaines_diffusion"] = m["nb_semaines_diffusion"].astype(int)
    m["qte_vendue_sans_diffusion"] = m["qte_vendue_total"] - m["qte_vendue_avec_diffusion"]
    m["ca_ttc_sans_diffusion"] = m["ca_ttc_total"] - m["ca_ttc_avec_diffusion"]
    ca = ["ca_ttc_total", "ca_ttc_avec_diffusion", "ca_ttc_sans_diffusion"]
    m[ca] = m[ca].round(2)
    debut, fin = serie.index.min(), serie.index.max()
    premier_complet = (debut - SEMAINE).to_period("M") != debut.to_period("M")
    dernier_complet = (fin + SEMAINE).to_period("M") != fin.to_period("M")
    m["partiel"] = False
    if not premier_complet:
        m.loc[m.index.min(), "partiel"] = True
    if not dernier_complet:
        m.loc[m.index.max(), "partiel"] = True
    return m.reset_index()


def kpi_produit(serie: pd.DataFrame, bandes: list, diffusions: pd.DataFrame) -> dict:
    """Indicateurs clés d'un produit sur la période de la série."""
    diff = serie["statut"].eq("diffusee")
    # Une semaine diffusée en rupture ne mesure pas l'effet de l'écran (rien à vendre) :
    # on l'exclut de l'écart à la référence, et on la signale.
    diff_ok = diff & serie["rupture"].eq(0)
    ref = serie.loc[diff_ok, "reference"].sum()
    vendu_diff = serie.loc[diff_ok, "qte_vendue"].sum()
    moy_diff = serie.loc[diff, "qte_vendue"].mean() if diff.any() else None
    moy_hors = serie.loc[serie["statut"].eq("hors"), "qte_vendue"].mean()
    return {
        "qte_vendue": int(serie["qte_vendue"].sum()),
        "ca_ttc": round(float(serie["ca_ttc"].sum()), 2),
        "nb_diffusions": len(diffusions),
        "nb_semaines_diffusion": int(diff.sum()),
        "ca_pendant_diffusion": round(float(serie.loc[diff, "ca_ttc"].sum()), 2),
        "qte_moy_sem_diffusion": None if moy_diff is None else round(float(moy_diff), 1),
        "qte_moy_sem_hors_diffusion": None if pd.isna(moy_hors) else round(float(moy_hors), 1),
        "ecart_brut_%": (None if moy_diff is None or not moy_hors
                         else round((moy_diff / moy_hors - 1) * 100)),
        "ecart_reference_%": round((vendu_diff / ref - 1) * 100) if ref > 0 else None,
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
    p = etoile.produits.set_index("code_produit").loc[code]
    return {
        "code": code,
        "produit": {"libelle": p["libelle"], "categorie": p["categorie"], "marque": p["marque"],
                    "fournisseur": p["code_fournisseur"], "prix_vente_ttc": float(p["prix_vente_ttc"])},
        "serie": serie,
        "bandes": bandes,
        "diffusions": diffusions,
        "mois": ventes_mensuelles_produit(serie),
        "kpi": kpi_produit(serie, bandes, diffusions),
        "nb_apres": nb_apres,
    }
