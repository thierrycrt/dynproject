"""Vérifie la fiabilité du risque de rupture (src/dynproject/rupture.py).

On se replace à des dates passées, on calcule les probabilités avec les seules données connues
à cette date, puis on compare avec les ruptures réellement observées ensuite. Comme dans le calcul
réel, les produits déjà en rupture à la date de calcul sont exclus.

Lecture : dans chaque tranche de probabilité, « p_moy » (prédit) doit être proche de « taux_reel »
(observé). L'AUC mesure la capacité à CLASSER les produits du plus au moins risqué
(0,5 = hasard, 1 = parfait).

Usage :
  python scripts/backtest_rupture.py
  python scripts/backtest_rupture.py --simulations 500
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from dynproject import rupture
from dynproject.chargement import charger_etoile


def auc(y, p) -> float:
    """AUC sans dépendance externe (statistique de Mann-Whitney)."""
    rangs = pd.Series(p).rank().to_numpy()
    n1 = y.sum()
    n0 = len(y) - n1
    return (rangs[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulations", type=int, default=1000, help="scénarios simulés par produit (défaut : 1000)")
    args = p.parse_args()

    tout = rupture.charger_donnees(charger_etoile())
    ventes = tout.ventes
    dates = pd.date_range("2023-03-06", ventes["semaine"].max() - pd.Timedelta(days=60), freq="13W-MON")
    lignes = []
    for i, d in enumerate(dates):
        res, _ = rupture.calculer_risques(tout.avant(d), d, args.simulations, graine=i + 1, sans_commande=False)
        futur = ventes[ventes["semaine"] >= d]
        for _, r in res.iterrows():
            f = futur[futur["code_produit"] == r["code_produit"]]
            for h in rupture.HORIZONS:
                observe = f.loc[f["semaine"] < d + pd.Timedelta(days=h), "rupture"].max()
                lignes.append((h, r[f"proba_rupture_{h}j"], int(observe == 1)))
        print(f"  {d.date()} ok", file=sys.stderr)

    res = pd.DataFrame(lignes, columns=["horizon_j", "p", "observe"])
    res["tranche"] = pd.cut(res["p"], [-0.01, 0.05, 0.2, 0.5, 0.8, 1.0])
    print("\nCalibration par tranche de probabilité :")
    print(res.groupby(["horizon_j", "tranche"], observed=True)
             .agg(n=("observe", "size"), p_moy=("p", "mean"), taux_reel=("observe", "mean")).round(3))
    print("\nSynthèse :")
    for h, g in res.groupby("horizon_j"):
        print(f"  {h:>2} j : prédit {g['p'].mean():.1%} | observé {g['observe'].mean():.1%} "
              f"| AUC {auc(g['observe'].to_numpy(), g['p'].to_numpy()):.2f}")


if __name__ == "__main__":
    main()
