"""Prévision de la demande des 4 prochaines semaines, pour chaque produit, expliquée étape par étape.

Le script affiche ce qu'il fait à chaque étape, puis écrit dans out/prevision/, un fichier par pharmacie
(<code>_<nom>, ex. PH01_Pharmacie_du_Centre) :
  evaluation_<code>_<nom>.csv             erreur de chaque méthode, par horizon, sur les 52 dernières semaines
  evaluation_categories_<code>_<nom>.csv  erreur du modèle par catégorie
  importance_variables_<code>_<nom>.csv   quelles variables le modèle utilise le plus
  previsions_<code>_<nom>.csv             la demande prévue des 4 semaines qui suivent les données

Usage :
  python scripts/predic_ventes.py                                     (PH01)
  python scripts/predic_ventes.py --pharmacie PH02 --semaines-test 26 (évaluer sur les 26 dernières semaines)
  python scripts/predic_ventes.py --pharmacie PH03 --rapide           (sans l'importance des variables)
"""
import argparse
import sys
import time
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
from sklearn.inspection import permutation_importance

from dynproject import config, prevision, suivi
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile, ecrire_csv
from dynproject.diffusions import SEMAINE


def etape(n: int, titre: str) -> None:
    print(f"\n{'=' * 78}\nÉTAPE {n} — {titre}\n{'=' * 78}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--semaines-test", type=int, default=52, help="semaines gardées pour le test (défaut : 52)")
    p.add_argument("--rapide", action="store_true", help="ne calcule pas l'importance des variables")
    ajouter_option_pharmacie(p)
    args = p.parse_args()
    with suivi.execution("predic_ventes", pharmacie=args.pharmacie, semaines_test=args.semaines_test,
                         rapide=args.rapide) as s:
        prevoir(args, s)


def prevoir(args, s: suivi.Suivi) -> None:
    sortie = config.DOSSIER_OUT / "prevision"
    pd.set_option("display.width", 200)

    # ------------------------------------------------------------------------------------------------
    etape(1, "Charger les données")
    etoile = charger_etoile(args.pharmacie)
    v = etoile.ventes
    print(f"Pharmacie : {etoile.libelle}")
    print(f"{len(v):,} lignes (produit x semaine) · {v['code_produit'].nunique()} produits · "
          f"du {v['semaine'].min().date()} au {v['semaine'].max().date()}")
    print("On prévoit la colonne `demande` et non `qte_vendue` : pendant une rupture, les ventes sont")
    print("plafonnées par le stock, alors que c'est le besoin des clients qu'il faut prévoir pour commander.")

    # ------------------------------------------------------------------------------------------------
    etape(2, "Construire la table d'apprentissage")
    x = prevision.table_apprentissage(etoile)
    print("Une ligne = (produit, semaine d'origine t, horizon h) ; la cible = la demande en t + h, h = 1 à 4.")
    s.parametres(variables=", ".join(prevision.VARIABLES), horizons=", ".join(map(str, sorted(x["horizon"].unique()))))
    print(f"{len(x):,} lignes. Les 56 premières semaines de chaque produit sont écartées : il faut un an")
    print("d'historique pour calculer les variables « l'an dernier ».")
    print("\nVariables d'entrée (toutes connues à la fin de la semaine t, sauf la promo planifiée) :")
    for nom, sens in prevision.VARIABLES.items():
        print(f"  {nom:18} {sens}")

    # ------------------------------------------------------------------------------------------------
    etape(3, "Découper dans le temps (jamais au hasard)")
    debut_test = v["semaine"].max() - (args.semaines_test - 1) * SEMAINE
    app, test = prevision.decouper(x, debut_test)
    print(f"Apprentissage : cibles du {app['semaine_cible'].min().date()} au {app['semaine_cible'].max().date()} "
          f"({len(app):,} lignes)")
    print(f"Test          : cibles du {test['semaine_cible'].min().date()} au {test['semaine_cible'].max().date()} "
          f"({len(test):,} lignes)")
    s.parametres(debut_test=debut_test.date(), lignes_apprentissage=len(app), lignes_test=len(test))
    print("Le modèle n'a jamais vu les semaines de test : c'est la situation réelle, où l'on prévoit l'inconnu.")

    # ------------------------------------------------------------------------------------------------
    etape(4, "Entraîner le modèle")
    print("Modèle : gradient boosting d'arbres (HistGradientBoostingRegressor de scikit-learn, même famille")
    print("que XGBoost). Des centaines de petits arbres de décision sont ajoutés un par un, chacun corrigeant")
    print("les erreurs des précédents. Perte « poisson » : adaptée à des comptages d'unités vendues.")
    m = prevision.modele()
    debut_fit = time.perf_counter()
    m.fit(prevision.matrice(app), app["cible"])
    duree_fit = time.perf_counter() - debut_fit
    print(f"Entraîné : {m.n_iter_} arbres en {duree_fit:.1f} s.")
    s.parametres({f"modele.{k}": v for k, v in m.get_params().items()}, modele=type(m).__name__)
    s.mesures({"arbres_apprentissage": m.n_iter_, "duree_fit_s": duree_fit})

    # ------------------------------------------------------------------------------------------------
    etape(5, "Comparer aux méthodes simples sur la période de test")
    print("Un modèle ne vaut quelque chose que s'il fait mieux que des règles simples :")
    print("  naïf                   = la demande de la dernière semaine connue")
    print("  moyenne 4 semaines     = la moyenne des 4 dernières semaines")
    print("  naïf saisonnier recalé = la règle de reference.py (l'an dernier x tendance)")
    print("Mesures : MAE = erreur moyenne en unités ; WAPE = erreur totale / volume total ; "
          "biais = sur- ou sous-estimation.")
    previsions_test = {**prevision.references(test),
                       "modèle": pd.Series(m.predict(prevision.matrice(test)), index=test.index)}
    evaluation = prevision.evaluer(test, previsions_test).round(2)
    tableau = evaluation.pivot(index="methode", columns="horizon", values="WAPE_%")
    tableau = tableau[[1, 2, 3, 4, "tous"]].sort_values("tous", ascending=False)
    print("\nWAPE (%) par horizon — plus c'est bas, mieux c'est :")
    print(tableau.to_string(float_format=lambda f: f"{f:5.1f}"))
    meilleure_ref = tableau.drop(index="modèle")["tous"].min()
    gain = (1 - tableau.loc["modèle", "tous"] / meilleure_ref) * 100
    biais = evaluation.query("methode == 'modèle' and horizon == 'tous'")["biais_%"].iat[0]
    # Suivi MLflow : mae, rmse, mape, pire_erreur, wape, biais (prevision.mesures_detaillees)
    #   au premier niveau  -> le modèle, sur toute la période de test (tous horizons)
    #   modèle/h1/mae ...  -> chaque méthode, par horizon et tous horizons (tous/)
    for nom, p in previsions_test.items():
        for h, idx in list(test.groupby("horizon").groups.items()) + [("tous", test.index)]:
            s.mesures(prevision.mesures_detaillees(test.loc[idx, "cible"], p.loc[idx]),
                      prefixe=f"{nom}/{h if h == 'tous' else f'h{h}'}/")
    s.mesures(prevision.mesures_detaillees(test["cible"], previsions_test["modèle"]))
    s.mesures({"gain_vs_meilleure_reference_%": gain})
    print(f"\nLe modèle réduit l'erreur de {gain:.0f} % par rapport à la meilleure méthode simple "
          f"(biais {biais:+.1f} %).")

    par_cat = (test.assign(prev=previsions_test["modèle"])
               .groupby("categorie", observed=True)
               .apply(lambda d: pd.Series(prevision.mesures(d["cible"], d["prev"])), include_groups=False)
               .round(1).sort_values("WAPE_%"))
    print("\nErreur du modèle par catégorie (tous horizons) :")
    print(par_cat.to_string())
    for cat, g in test.groupby("categorie", observed=True):
        s.mesures(prevision.mesures_detaillees(g["cible"], previsions_test["modèle"].loc[g.index]),
                  prefixe=f"categorie/{cat}/")

    # ------------------------------------------------------------------------------------------------
    if not args.rapide:
        etape(6, "Comprendre ce que le modèle utilise (importance par permutation)")
        print("On mélange une variable au hasard et on regarde de combien l'erreur augmente :")
        print("plus elle augmente, plus le modèle s'appuyait sur cette variable.")
        echantillon = test.sample(min(15000, len(test)), random_state=0)
        imp = permutation_importance(m, prevision.matrice(echantillon), echantillon["cible"],
                                     scoring="neg_mean_absolute_error", n_repeats=3, random_state=0)
        importance = (pd.DataFrame({"variable": list(prevision.VARIABLES),
                                    "hausse_MAE": imp.importances_mean})
                      .sort_values("hausse_MAE", ascending=False).round(3))
        for _, r in importance.head(8).iterrows():
            print(f"  {r['variable']:18} +{r['hausse_MAE']:.2f} unité d'erreur si on la mélange")
        chemin = ecrire_csv(importance, sortie / f"importance_variables_{etoile.suffixe}.csv")
        s.mesures(dict(zip(importance["variable"], importance["hausse_MAE"])), prefixe="importance/")
        s.fichier(chemin, "prevision")

    # ------------------------------------------------------------------------------------------------
    etape(7, "Prévoir les 4 prochaines semaines")
    print("On ré-entraîne sur TOUT l'historique connu (y compris les semaines de test), puis on part de la")
    print("dernière semaine des données. Hypothèse : aucune promo n'est prévue (elle n'est pas dans les données).")
    connues = x[x["cible"].notna()]
    debut_fit = time.perf_counter()
    m_final = prevision.modele().fit(prevision.matrice(connues), connues["cible"])
    s.mesures({"duree_fit_s": time.perf_counter() - debut_fit}, prefixe="final/")
    futur = prevision.lignes_futures(x)
    futur["prevision"] = m_final.predict(prevision.matrice(futur))
    resultat = (futur.merge(etoile.produits[["code_produit", "libelle"]], on="code_produit")
                [["code_produit", "libelle", "categorie", "horizon", "semaine_cible", "d_0", "moy_4", "prevision"]]
                .rename(columns={"d_0": "demande_derniere_semaine", "moy_4": "moyenne_4_semaines"})
                .sort_values(["code_produit", "horizon"]))
    resultat["prevision"] = resultat["prevision"].round(1)
    print(f"Semaines prévues : {', '.join(str(d.date()) for d in sorted(resultat['semaine_cible'].unique()))}")
    total = resultat.groupby("semaine_cible")["prevision"].sum().round()
    print(f"Demande totale prévue ({resultat['code_produit'].nunique()} produits) : "
          + " · ".join(f"{d.date()} : {q:,.0f}" for d, q in total.items()))
    print("\nExemple, les 3 produits à la plus forte demande prévue :")
    top3 = resultat.groupby("code_produit")["prevision"].sum().nlargest(3).index
    exemple = resultat[resultat["code_produit"].isin(top3)]
    print(exemple.pivot_table(index=["code_produit", "libelle"], columns="horizon", values="prevision")
          .to_string(float_format=lambda f: f"{f:6.1f}"))

    # ------------------------------------------------------------------------------------------------
    s.mesures({"arbres_final": m_final.n_iter_})
    s.mesures({f"demande_prevue_h{h}": q for h, q in resultat.groupby("horizon")["prevision"].sum().items()})
    s.modele_sklearn(m_final, "modele_demande", exemple=prevision.matrice(futur).head(5))

    # ------------------------------------------------------------------------------------------------
    for chemin in (ecrire_csv(evaluation, sortie / f"evaluation_{etoile.suffixe}.csv"),
                   ecrire_csv(par_cat.reset_index(), sortie / f"evaluation_categories_{etoile.suffixe}.csv"),
                   ecrire_csv(resultat, sortie / f"previsions_{etoile.suffixe}.csv")):
        s.fichier(chemin, "prevision")
    print(f"\nFichiers écrits dans {sortie}")


if __name__ == "__main__":
    main()
