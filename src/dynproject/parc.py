"""Indicateurs de tout le parc d'écrans : la page ventes_TGs (scripts/moy_ventes_tgs.py).

Point d'entrée : performance_parc(etoile, nb). On appelle fiche_emplacement() pour chaque emplacement
et on additionne : les chiffres d'une TG sont donc ceux de sa fiche.
"""
import pandas as pd

from . import config
from .chargement import Etoile
from .diffusions import SEMAINE
from .emplacement import fiche_emplacement


def valoriser(semaines: pd.DataFrame, produits: pd.DataFrame) -> pd.DataFrame:
    """Passe des unités aux euros, pour chaque semaine-produit.

    CA de référence = référence x prix pratiqué cette semaine-là (ca_ttc / qte_vendue) :
    même prix, seules les quantités changent. Semaine sans vente -> prix catalogue.
    Gains (unités et euros) = observé - référence, mis à 0 pour les semaines en rupture.
    """
    s = semaines.merge(produits[["code_produit", "prix_vente_ttc"]], on="code_produit", how="left")
    prix = (s["ca_ttc"] / s["qte_vendue"]).where(s["qte_vendue"] > 0, s["prix_vente_ttc"])
    s["ca_reference"] = s["reference"] * prix
    s["gain_qte"] = (s["qte_vendue"] - s["reference"]).where(s["ok"], 0.0)
    s["gain_ca"] = (s["ca_ttc"] - s["ca_reference"]).where(s["ok"], 0.0)
    return s


def performance_parc(etoile: Etoile, nb: int = 52, cout_semaine: float = config.COUT_SEMAINE_DIFFUSION) -> dict:
    """Indicateurs de tous les emplacements sur les nb dernières semaines.

    - Évolution  = observé / référence - 1, semaines en rupture exclues.
    - Global     : une semaine-produit diffusée à deux endroits (TG + vitrine) n'est comptée qu'une fois.
    - Par écran  : quand un produit est sur deux écrans la même semaine, son gain est partagé à parts
                   égales -> somme des écrans = total du parc = total des barres mensuelles.
    - Rentabilité = CA additionnel / (semaines-produit x cout_semaine)   [cout_semaine = hypothèse].
    """
    fiches = {e: fiche_emplacement(etoile, e, nb) for e in etoile.emplacements["id_emplacement"]}
    debut, fin = next(iter(fiches.values()))["periode"]

    toutes = pd.concat([valoriser(f["semaines"], etoile.produits).assign(id_emplacement=e)
                        for e, f in fiches.items() if len(f["semaines"])], ignore_index=True)
    nb_ecrans = toutes.groupby(["code_produit", "semaine"])["id_emplacement"].transform("size")
    toutes["gain_ca_part"] = toutes["gain_ca"] / nb_ecrans

    # Par écran
    lignes = []
    for id_emp, f in fiches.items():
        s = toutes[toutes["id_emplacement"] == id_emp]
        ok = s[s["ok"]]
        ref, cout, gain = ok["reference"].sum(), len(s) * cout_semaine, float(s["gain_ca_part"].sum())
        lignes.append({
            "id_emplacement": id_emp, "libelle": f["emplacement"]["libelle"], "type": f["emplacement"]["type"],
            "nb_campagnes": f["kpi"]["nb_diffusions"], "nb_produits": f["kpi"]["nb_produits"],
            "nb_semaines_produit": len(s), "taux_occupation_%": f["kpi"]["taux_occupation_%"],
            "ca_ttc": round(float(s["ca_ttc"].sum()), 2),
            "gain_moyen_%": round((ok["qte_vendue"].sum() / ref - 1) * 100, 1) if ref > 0 else None,
            "ca_additionnel": round(gain, 2),
            "rentabilite": round(gain / cout, 2) if cout > 0 else None,
        })
    par_emplacement = pd.DataFrame(lignes).sort_values("ca_additionnel", ascending=False).reset_index(drop=True)

    # Global, dédoublonné par (produit, semaine)
    g = toutes.drop_duplicates(["code_produit", "semaine"])
    ok = g[g["ok"]]
    ca_obs, ca_ref = float(ok["ca_ttc"].sum()), float(ok["ca_reference"].sum())
    q_obs, q_ref = float(ok["qte_vendue"].sum()), float(ok["reference"].sum())
    par_ref = ok.groupby("code_produit")[["qte_vendue", "reference"]].sum()
    par_ref = par_ref[par_ref["reference"] > 0]
    kpi = {
        "ca_avec_exposition": round(ca_obs, 2), "ca_reference": round(ca_ref, 2),
        "ca_additionnel": round(ca_obs - ca_ref, 2),
        "evolution_ca_%": round((ca_obs / ca_ref - 1) * 100, 1) if ca_ref > 0 else None,
        "volume_avec_exposition": int(q_obs), "volume_reference": round(q_ref),
        "volume_additionnel": round(q_obs - q_ref),
        "evolution_volume_%": round((q_obs / q_ref - 1) * 100, 1) if q_ref > 0 else None,
        "nb_references": len(par_ref),
        "nb_references_en_hausse": int((par_ref["qte_vendue"] > par_ref["reference"]).sum()),
        "nb_campagnes": int(par_emplacement["nb_campagnes"].sum()),
        "nb_semaines_rupture_exclues": int((~g["ok"]).sum()),
        "cout_semaine": cout_semaine,
    }

    # Mois par mois : CA additionnel par écran (une semaine compte pour le mois de son lundi)
    mensuel = (toutes.assign(mois=toutes["semaine"].dt.to_period("M").astype(str))
               .pivot_table(index="mois", columns="id_emplacement", values="gain_ca_part", aggfunc="sum")
               .reindex(pd.period_range(debut, fin, freq="M").astype(str))
               .reindex(columns=list(fiches)).fillna(0.0).round(2))
    mois_partiels = []
    if (debut - SEMAINE).to_period("M") == debut.to_period("M"):
        mois_partiels.append(str(debut.to_period("M")))
    if (fin + SEMAINE).to_period("M") == fin.to_period("M"):
        mois_partiels.append(str(fin.to_period("M")))

    return {"periode": (debut, fin), "nb": nb, "kpi": kpi, "par_emplacement": par_emplacement,
            "mensuel": mensuel, "mois_partiels": mois_partiels}
