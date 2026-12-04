"""
backtest_rupture.py
===================
Vérifie la fiabilité de risque_rupture.py : on se replace à des dates passées,
on calcule les probabilités avec les seules données connues à cette date,
puis on compare avec les ruptures réellement observées ensuite.

Lecture : dans chaque tranche de probabilité, « p_moy » (prédit) doit être
proche de « taux_reel » (observé). L'AUC mesure la capacité à CLASSER les
produits du plus au moins risqué (0,5 = hasard, 1 = parfait).

Usage : python backtest_rupture.py historique_parapharmacie_5ans.csv
"""
import sys

import numpy as np
import pandas as pd

import risque_rupture as rr


def auc(y, p):
    """AUC sans dépendance externe (statistique de Mann-Whitney)."""
    rangs = pd.Series(p).rank().to_numpy()
    n1 = y.sum(); n0 = len(y) - n1
    return (rangs[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def main(fichier, simulations=1000):
    full = rr.charger(fichier)
    rng = np.random.default_rng(1)
    lignes = []
    dates = pd.date_range("2023-03-06", full["semaine"].max() - pd.Timedelta(days=60), freq="13W-MON")
    for d in dates:
        df = full[full["semaine"] < d]                      # ce qu'on savait à la date d
        idx = rr.indices_saisonniers(df)
        params = rr.parametres_demande(df, idx)
        fiab = rr.fiabilite_fournisseurs(df, d)
        ouvertes = rr.commandes_ouvertes(df, d)
        regles = rr.politique_reappro(df)
        etat = df[df["semaine"] == df["semaine"].max()].set_index("code_produit")
        futur = full[full["semaine"] >= d]
        for code, e in etat.iterrows():
            r = regles.loc[code]
            pr, _ = rr.simuler_produit(
                e["stock_fin"], params[code], ouvertes[ouvertes["code_produit"] == code],
                fiab.get(e["fournisseur"], {"taux_perte": 0.0, "retards": np.array([0])}),
                d, idx, simulations, rng,
                regle=(r["couv_commande"], r["couv_cible"]),
                delai_j=int(e["delai_standard_sem"]) * 7, colis=int(e["conditionnement"]))
            f = futur[futur["code_produit"] == code]
            for h in rr.HORIZONS:
                observe = f.loc[f["semaine"] < d + pd.Timedelta(days=h), "rupture"].max()
                lignes.append((h, pr[h], int(observe == 1)))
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
    main(sys.argv[1])
