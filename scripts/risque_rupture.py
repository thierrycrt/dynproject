"""Risque de rupture de stock à 15, 30 et 60 jours, pour chaque produit encore en stock.

Les produits déjà en rupture sont exclus du calcul : ils sont seulement comptés dans
« ruptures_actuelles ». La méthode est décrite dans src/dynproject/rupture.py.
Demande prévue : --methode simple (défaut, niveau récent x saisonnalité) ou --methode ml
(le modèle de prevision.py). Le backtest montre que ml ne fait pas mieux ici : voir rupture.py.

Écrit dans out/rupture/, un fichier par pharmacie (<code>_<nom>, ex. PH01_Pharmacie_du_Centre) :
  risques_rupture_<code>_<nom>.csv          1 ligne par produit en stock, du plus au moins risqué
  risques_rupture_tuiles_<code>_<nom>.json  les compteurs des tuiles de la page d'accueil

Usage :
  python scripts/risque_rupture.py                                  (PH01)
  python scripts/risque_rupture.py --pharmacie PH02 --date-ref 2026-11-16 --simulations 5000
  python scripts/risque_rupture.py --pharmacie PH03 --methode ml
"""
import argparse
import json
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, rupture, suivi
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile, ecrire_csv, nombre_simulations


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--date-ref", help="date de calcul (défaut : semaine suivant la dernière semaine connue)")
    p.add_argument("--simulations", type=nombre_simulations, default=5000,
                   help="scénarios simulés par produit (défaut : 5000)")
    p.add_argument("--graine", type=int, default=42, help="graine du tirage aléatoire (défaut : 42)")
    p.add_argument("--methode", choices=rupture.METHODES, default="simple",
                   help="prévision de la demande : simple (défaut) ou ml (modèle de prevision.py)")
    ajouter_option_pharmacie(p)
    args = p.parse_args()
    sortie = config.DOSSIER_OUT / "rupture"

    with suivi.execution("risque_rupture", pharmacie=args.pharmacie, date_ref=args.date_ref,
                         simulations=args.simulations, graine=args.graine, methode=args.methode) as s:
        etoile = charger_etoile(args.pharmacie)
        print(f"Pharmacie : {etoile.libelle}")
        donnees = rupture.charger_donnees(etoile)
        res, tuiles = rupture.calculer_risques(donnees, args.date_ref, args.simulations, args.graine,
                                               methode=args.methode)

        tuiles = {"pharmacie": etoile.pharmacie, "nom_pharmacie": etoile.nom_pharmacie, **tuiles}
        chemin_csv = ecrire_csv(res, sortie / f"risques_rupture_{etoile.suffixe}.csv")
        chemin_json = sortie / f"risques_rupture_tuiles_{etoile.suffixe}.json"
        chemin_json.write_text(json.dumps(tuiles, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"Date de calcul : {tuiles['date_calcul']}  |  {len(res)} produits en stock évalués  |  "
              f"{tuiles['ruptures_actuelles']} déjà en rupture (exclus)  |  {args.simulations} simulations/produit"
              f"  |  demande : {args.methode}")
        print(json.dumps(tuiles, ensure_ascii=False, indent=2))
        cols = ["code_produit", "libelle", "stock_actuel", "couverture_jours"] + \
               [f"proba_rupture_{h}j" for h in rupture.HORIZONS]
        print("\nTop 10 des produits les plus à risque :")
        print(res[cols].head(10).to_string(index=False))
        print(f"\nFichiers écrits : {chemin_csv}\n                  {chemin_json}")

        s.tags(date_calcul=tuiles.get("date_calcul"))
        s.mesures({**tuiles, "produits_evalues": len(res)})
        s.mesures({f"proba_moyenne_{h}j": res[f"proba_rupture_{h}j"].mean() for h in rupture.HORIZONS})
        if args.methode == "ml":       # erreur du modèle de demande sur ses semaines de validation + durée du fit
            s.mesures(rupture.VALIDATION_ML)
        s.fichier(chemin_csv, "rupture")
        s.fichier(chemin_json, "rupture")


if __name__ == "__main__":
    main()
