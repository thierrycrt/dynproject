"""Tuile HTML « Couverture produits à risque » de la page d'accueil, écrite dans out/.

Lit les résultats de scripts/risque_rupture.py (out/rupture/) et remplit le modèle
src/dynproject/templates/tuile.html.j2. Le script ne contient ni calcul ni HTML :
la sélection est dans rupture.py, la mise en page dans pages.py et le modèle.

La tuile ne montre que des produits encore en stock : les produits déjà en rupture sont
seulement comptés (dans le sous-titre).

Usage :
  python scripts/generer_tuile.py --ouvrir
  python scripts/generer_tuile.py --top 8 --horizon 30 --ouvrir
  python scripts/generer_tuile.py --calculer --ouvrir     (relance d'abord le calcul du risque)
"""
import argparse
import json
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from dynproject import config, pages, rupture
from dynproject.chargement import charger_etoile

DOSSIER_RUPTURE = config.DOSSIER_OUT / "rupture"


def lire_resultats():
    """Les fichiers écrits par scripts/risque_rupture.py."""
    chemin_csv = DOSSIER_RUPTURE / "risques_rupture.csv"
    chemin_json = DOSSIER_RUPTURE / "risques_rupture_tuiles.json"
    if not chemin_csv.exists() or not chemin_json.exists():
        raise SystemExit(f"{DOSSIER_RUPTURE} incomplet. Lancez d'abord : python scripts/risque_rupture.py "
                         "(ou ajoutez --calculer)")
    res = pd.read_csv(chemin_csv, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL, encoding="utf-8-sig")
    return res, json.loads(chemin_json.read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--top", type=int, default=5, help="nombre de produits affichés (défaut : 5)")
    p.add_argument("--horizon", type=int, choices=rupture.HORIZONS, default=15,
                   help="horizon du risque, en jours (défaut : 15)")
    p.add_argument("--calculer", action="store_true",
                   help="recalcule le risque au lieu de lire out/rupture/ (sans réécrire ces fichiers)")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la tuile dans le navigateur")
    args = p.parse_args()

    if args.calculer:
        res, compteurs = rupture.calculer_risques(rupture.charger_donnees(charger_etoile()))
    else:
        res, compteurs = lire_resultats()

    selection = rupture.selection_tuile(res, args.horizon, args.top)
    chemin = pages.page_tuile(selection, config.DOSSIER_OUT / "tuile_couverture.html", args.horizon, compteurs)

    print(f"Calcul du {compteurs['date_calcul']} · risque à {args.horizon} j · "
          f"{compteurs['ruptures_actuelles']} produits déjà en rupture (non affichés)")
    for _, r in selection.iterrows():
        print(f"  {r['code_produit']} {r['libelle'][:30]:<30} couverture {r['couverture_jours']:>5.1f} j  "
              f"risque {r[f'proba_rupture_{args.horizon}j']:.0%}")
    print(f"Tuile : {chemin}")
    if args.ouvrir:
        pages.ouvrir(chemin)


if __name__ == "__main__":
    main()
