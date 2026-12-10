"""Vérifie la fiabilité du risque de rupture (src/dynproject/rupture.py).

On se replace à des dates passées, on calcule les probabilités avec les seules données connues
à cette date, puis on compare avec les ruptures réellement observées ensuite. Comme dans le calcul
réel, les produits déjà en rupture à la date de calcul sont exclus.

Lecture : dans chaque tranche de probabilité, « p_moy » (prédit) doit être proche de « taux_reel »
(observé). L'AUC mesure la capacité à CLASSER les produits du plus au moins risqué
(0,5 = hasard, 1 = parfait). Le score de Brier mesure l'écart entre probabilité et réalité
(0 = parfait ; plus c'est bas, mieux c'est).

Dates testées : tous les trimestres à partir de septembre 2023. La méthode ml a besoin d'environ
2 ans d'historique (1 an pour ses variables « l'an dernier » + 26 semaines pour mesurer son erreur) ;
les deux méthodes sont testées aux mêmes dates pour être comparables.

Usage :
  python scripts/backtest_rupture.py                         (PH01, compare les deux méthodes de demande)
  python scripts/backtest_rupture.py --pharmacie PH02 --methode ml --simulations 500
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from dynproject import rupture, suivi
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile, nombre_simulations

DEBUT = "2023-09-04"


def auc(y, p) -> float:
    """AUC sans dépendance externe (statistique de Mann-Whitney)."""
    rangs = pd.Series(p).rank().to_numpy()
    n1 = y.sum()
    n0 = len(y) - n1
    return (rangs[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def backtest(tout: rupture.Donnees, methode: str, simulations: int, s: suivi.Suivi | None = None) -> pd.DataFrame:
    """1 ligne par (date, produit, horizon) : probabilité prédite et rupture observée (0/1).

    Méthode ml : l'erreur du modèle de demande (mae, rmse, mape, pire_erreur, duree_fit_s) est enregistrée
    dans MLflow à chaque date testée (étape 0, 1, 2...) : une courbe par mesure.
    """
    ventes = tout.ventes
    dates = pd.date_range(DEBUT, ventes["semaine"].max() - pd.Timedelta(days=60), freq="13W-MON")
    lignes = []
    for i, d in enumerate(dates):
        res, _ = rupture.calculer_risques(tout.avant(d), d, simulations, graine=i + 1, sans_commande=False,
                                          methode=methode)
        if methode == "ml" and s is not None:
            s.mesures(rupture.VALIDATION_ML, etape=i)
        futur = ventes[ventes["semaine"] >= d]
        for _, r in res.iterrows():
            f = futur[futur["code_produit"] == r["code_produit"]]
            for h in rupture.HORIZONS:
                observe = f.loc[f["semaine"] < d + pd.Timedelta(days=h), "rupture"].max()
                lignes.append((methode, d, h, r[f"proba_rupture_{h}j"], int(observe == 1)))
        print(f"  {methode:6} {d.date()} ok", file=sys.stderr)
    return pd.DataFrame(lignes, columns=["methode", "date", "horizon_j", "p", "observe"])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulations", type=nombre_simulations, default=1000,
                   help="scénarios simulés par produit (défaut : 1000)")
    p.add_argument("--methode", choices=rupture.METHODES, help="une seule méthode (défaut : les deux)")
    ajouter_option_pharmacie(p)
    args = p.parse_args()

    with suivi.execution("backtest_rupture", pharmacie=args.pharmacie, simulations=args.simulations,
                         methodes=args.methode or " ".join(rupture.METHODES), debut=DEBUT) as s:
        etoile = charger_etoile(args.pharmacie)
        print(f"Pharmacie : {etoile.libelle}")
        tout = rupture.charger_donnees(etoile)
        res = pd.concat([backtest(tout, m, args.simulations, s) for m in ([args.methode] if args.methode
                                                                          else rupture.METHODES)])
        res["tranche"] = pd.cut(res["p"], [-0.01, 0.05, 0.2, 0.5, 0.8, 1.0])
        calibration = (res.groupby(["methode", "horizon_j", "tranche"], observed=True)
                       .agg(n=("observe", "size"), p_moy=("p", "mean"), taux_reel=("observe", "mean")).round(3))
        print("\nCalibration par tranche de probabilité :")
        print(calibration)
        s.texte(calibration.reset_index().to_csv(index=False, sep=";", decimal=","), "calibration.csv")
        print("\nSynthèse :")
        for (m, h), g in res.groupby(["methode", "horizon_j"]):
            brier = ((g["p"] - g["observe"]) ** 2).mean()
            score_auc = auc(g["observe"].to_numpy(), g["p"].to_numpy())
            print(f"  {m:6} {h:>2} j : prédit {g['p'].mean():5.1%} | observé {g['observe'].mean():5.1%} "
                  f"| AUC {score_auc:.3f} | Brier {brier:.4f}")
            s.mesures({"AUC": score_auc, "Brier": brier, "predit_moyen": g["p"].mean(),
                       "observe_moyen": g["observe"].mean(), "n": len(g)}, prefixe=f"{m}/{h}j/")


if __name__ == "__main__":
    main()
