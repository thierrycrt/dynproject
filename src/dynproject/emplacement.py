"""Indicateurs d'un emplacement (une TG ou la vitrine) : la fiche emplacement (scripts/moy_fiche_emplacement.py).

Point d'entrée : fiche_emplacement(etoile, id_emplacement). Rien n'est recalculé ici : pour chaque
produit passé sur l'emplacement, on reprend sa série et sa référence de produit.py, puis on agrège.
"""
import pandas as pd

from .chargement import Etoile
from .diffusions import SEMAINE, semaines_en_diffusion
from .produit import diffusions_produit, serie_hebdo_produit

COLONNES_SEMAINE = ["semaine", "qte_vendue", "ca_ttc", "reference", "rupture", "ventes_perdues", "promo"]


def semaines_emplacement(etoile: Etoile, diffusions: pd.DataFrame, nb: int):
    """Grain « 1 ligne = 1 produit x 1 semaine sur l'emplacement », avec ventes et référence du produit.

    Rend (semaines, series) :
      semaines : le tableau au grain produit x semaine ; colonnes ajoutées : moy_hors (ventes hebdo
                 moyennes du produit hors diffusion) et ok (semaine utilisable : pas de rupture) ;
      series   : {code: série de serie_hebdo_produit}, réutilisée pour la table des diffusions.
    """
    fin = etoile.ventes["semaine"].max()
    sem = semaines_en_diffusion(diffusions, avec_id=True)
    sem = sem[sem["semaine"] <= fin]                       # une diffusion peut déborder après la dernière semaine
    series, moy_hors, lignes = {}, {}, []
    for code in sorted(sem["code_produit"].unique()):
        serie, _ = serie_hebdo_produit(etoile, code, nb)
        series[code] = serie
        moy_hors[code] = serie.loc[serie["statut"] == "hors", "qte_vendue"].mean()
        lignes.append(serie.reset_index()[COLONNES_SEMAINE].assign(code_produit=code))
    if lignes:
        sem = sem.merge(pd.concat(lignes), on=["semaine", "code_produit"], how="left")
    else:
        sem = sem.assign(**{c: pd.Series(dtype="float64") for c in COLONNES_SEMAINE[1:]})
    sem["moy_hors"] = sem["code_produit"].map(moy_hors)
    sem["ok"] = sem["rupture"].eq(0)
    return sem, series


def _semaines_par_emplacement(etoile: Etoile) -> pd.DataFrame:
    """Toutes les semaines diffusées (semaine, produit, emplacement), calculées une seule fois."""
    def calcul():
        d = etoile.diffusions
        lignes = [semaines_en_diffusion(g).assign(id_emplacement=e) for e, g in d.groupby("id_emplacement")]
        return pd.concat(lignes, ignore_index=True)
    return etoile.memo(("semaines_par_emplacement",), calcul)


def _agreger_produit(g: pd.DataFrame) -> pd.Series:
    """Indicateurs d'un produit sur ses semaines passées sur l'emplacement."""
    ok = g[g["ok"]]
    ref_ok, attendu = ok["reference"].sum(), g["moy_hors"].sum()
    return pd.Series({
        "nb_diffusions": g["id_diffusion"].nunique(),
        "nb_semaines": len(g),
        "qte_vendue": int(g["qte_vendue"].sum()),
        "ca_ttc": round(float(g["ca_ttc"].sum()), 2),
        "reference": round(float(g["reference"].sum()), 1),
        "ecart_reference_%": round((ok["qte_vendue"].sum() / ref_ok - 1) * 100) if ref_ok > 0 else None,
        "qte_moy_sem_hors_diffusion": round(float(g["moy_hors"].iloc[0]), 1),
        "ecart_brut_%": round((g["qte_vendue"].sum() / attendu - 1) * 100) if attendu > 0 else None,
        "nb_semaines_rupture": int(g["rupture"].sum()),
        "ventes_perdues": int(g["ventes_perdues"].sum()),
        "promo_toutes_semaines": bool(g["promo"].eq(1).all()),
    })


def fiche_emplacement(etoile: Etoile, id_emplacement: str, nb: int = 52) -> dict:
    """Indicateurs cumulés des produits diffusés sur un emplacement, sur les nb dernières semaines.

    Écart brut    = ventes des semaines sur l'emplacement / (ces semaines x rythme hors diffusion du produit) - 1
                    -> chaque produit est comparé à son propre rythme habituel.
    Écart corrigé = ventes / référence sans écran - 1, semaines en rupture exclues.
    """
    emp = etoile.emplacements.set_index("id_emplacement")
    if id_emplacement not in emp.index:
        raise KeyError(f"Emplacement inconnu : {id_emplacement} (possibles : {', '.join(emp.index)})")
    e = emp.loc[id_emplacement]
    fin = etoile.ventes["semaine"].max()
    debut = fin - (nb - 1) * SEMAINE

    diff = etoile.diffusions[(etoile.diffusions["id_emplacement"] == id_emplacement)
                             & etoile.diffusions["date_debut"].between(debut, fin)]
    sem, series = semaines_emplacement(etoile, diff, nb)

    # Par produit
    colonnes = ["code_produit", "libelle", "nb_diffusions", "nb_semaines", "qte_vendue", "ca_ttc", "reference",
                "ecart_reference_%", "qte_moy_sem_hors_diffusion", "ecart_brut_%", "nb_semaines_rupture",
                "ventes_perdues", "promo_toutes_semaines"]
    if len(sem):
        par_produit = (sem.groupby("code_produit")[sem.columns.drop("code_produit")].apply(_agreger_produit)
                       .reset_index().merge(etoile.produits[["code_produit", "libelle"]], on="code_produit")
                       [colonnes].sort_values("qte_vendue", ascending=False).reset_index(drop=True))
    else:
        par_produit = pd.DataFrame(columns=colonnes)

    # Semaine par semaine (graphique d'occupation)
    toutes = pd.date_range(debut, fin, freq="7D")
    ref_hebdo = (sem.groupby("semaine")["reference"].sum(min_count=1).reindex(toutes) if len(sem)
                 else pd.Series(index=toutes, dtype="float64"))

    # Indicateurs cumulés
    ok = sem[sem["ok"]] if len(sem) else sem
    ref_ok = ok["reference"].sum() if len(sem) else 0
    vendu_ok = ok["qte_vendue"].sum() if len(sem) else 0
    attendu = sem["moy_hors"].sum() if len(sem) else 0
    occupees = sem["semaine"].nunique() if len(sem) else 0
    kpi = {
        "nb_produits": int(par_produit["code_produit"].nunique()),
        "nb_diffusions": len(diff),
        "nb_semaines_occupees": int(occupees),
        "taux_occupation_%": round(occupees / nb * 100),
        "nb_semaines_produit": len(sem),
        "qte_vendue": int(sem["qte_vendue"].sum()) if len(sem) else 0,
        "ca_ttc": round(float(sem["ca_ttc"].sum()), 2) if len(sem) else 0.0,
        "ecart_brut_%": round((sem["qte_vendue"].sum() / attendu - 1) * 100) if attendu > 0 else None,
        "ecart_reference_%": round((vendu_ok / ref_ok - 1) * 100) if ref_ok > 0 else None,
        "gain_estime_unites": int(round(vendu_ok - ref_ok)) if ref_ok > 0 else None,
        "nb_semaines_rupture": int(sem["rupture"].sum()) if len(sem) else 0,
        "ventes_perdues": int(sem["ventes_perdues"].sum()) if len(sem) else 0,
        "promo_toutes_semaines": bool(len(sem) and sem["promo"].eq(1).all()),
        "max_produits_meme_semaine": int(sem.groupby("semaine").size().max()) if len(sem) else 0,
    }

    # Table des diffusions (reprise de produit.py) + « le produit était-il aussi diffusé ailleurs ? »
    if series:
        diffusions = pd.concat([diffusions_produit(etoile, c, s) for c, s in series.items()], ignore_index=True)
        diffusions = (diffusions[diffusions["id_diffusion"].isin(diff["id_diffusion"])]
                      .merge(diff[["id_diffusion", "code_produit"]], on="id_diffusion")
                      .merge(etoile.produits[["code_produit", "libelle"]], on="code_produit")
                      .sort_values(["date_debut", "code_produit"]).reset_index(drop=True))
        ailleurs = _semaines_par_emplacement(etoile)
        ailleurs = ailleurs[ailleurs["id_emplacement"] != id_emplacement]
        ailleurs = set(zip(ailleurs["semaine"], ailleurs["code_produit"]))
        diffusions["aussi_ailleurs"] = [any((d + k * SEMAINE, c) in ailleurs for k in range(n)) for d, c, n in
                                        zip(diffusions["date_debut"], diffusions["code_produit"],
                                            diffusions["nb_semaines"])]
    else:
        diffusions = pd.DataFrame()

    return {
        "id_emplacement": id_emplacement,
        "emplacement": {"libelle": e["libelle"], "type": e["type_emplacement"],
                        "categorie": None if pd.isna(e["categorie"]) else e["categorie"]},
        "periode": (debut, fin), "nb": nb, "kpi": kpi, "par_produit": par_produit,
        "semaines": sem, "ref_hebdo": ref_hebdo, "diffusions": diffusions,
    }
