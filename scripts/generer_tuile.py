"""Tuile HTML « Couverture produits à risque » de la page d'accueil, écrite dans out/.

Lit les résultats de scripts/risque_rupture.py (out/rupture/) et remplit le modèle
src/dynproject/templates/tuile.html.j2. Le script ne contient ni calcul ni HTML :
la sélection est dans rupture.py, la mise en page dans pages.py et le modèle.

La tuile ne montre que des produits encore en stock : les produits déjà en rupture sont
seulement comptés (dans le sous-titre).

Un fichier par pharmacie : out/tuile_couverture_<code>_<nom de la pharmacie>.html

Usage :
  python scripts/generer_tuile.py --ouvrir                              (PH01)
  python scripts/generer_tuile.py --pharmacie PH02 --top 8 --horizon 30 --ouvrir
  python scripts/generer_tuile.py --pharmacie PH03 --calculer --ouvrir  (relance d'abord le calcul du risque)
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

from dynproject import config, pages, rupture, suivi
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile

DOSSIER_RUPTURE = config.DOSSIER_OUT / "rupture"


def lire_resultats(suffixe: str, pharmacie: str):
    """Les fichiers écrits par scripts/risque_rupture.py pour une pharmacie."""
    chemin_csv = DOSSIER_RUPTURE / f"risques_rupture_{suffixe}.csv"
    chemin_json = DOSSIER_RUPTURE / f"risques_rupture_tuiles_{suffixe}.json"
    if not chemin_csv.exists() or not chemin_json.exists():
        raise SystemExit(f"{chemin_csv.name} introuvable dans {DOSSIER_RUPTURE}. Lancez d'abord : "
                         f"python scripts/risque_rupture.py --pharmacie {pharmacie} (ou ajoutez --calculer)")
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
    ajouter_option_pharmacie(p)
    args = p.parse_args()

    with suivi.execution("generer_tuile", pharmacie=args.pharmacie, top=args.top, horizon=args.horizon,
                         calculer=args.calculer) as s:
        etoile = charger_etoile(args.pharmacie)
        if args.calculer:
            res, compteurs = rupture.calculer_risques(rupture.charger_donnees(etoile))
        else:
            res, compteurs = lire_resultats(etoile.suffixe, etoile.pharmacie)

        selection = rupture.selection_tuile(res, args.horizon, args.top)
        chemin = pages.page_tuile(selection, config.DOSSIER_OUT / f"tuile_couverture_{etoile.suffixe}.html",
                                  args.horizon, compteurs, etoile.libelle)
        print(f"Pharmacie : {etoile.libelle}")

        print(f"Calcul du {compteurs['date_calcul']} · risque à {args.horizon} j · "
              f"{compteurs['ruptures_actuelles']} produits déjà en rupture (non affichés)")
        for _, r in selection.iterrows():
            print(f"  {r['code_produit']} {r['libelle'][:30]:<30} couverture {r['couverture_jours']:>5.1f} j  "
                  f"risque {r[f'proba_rupture_{args.horizon}j']:.0%}")
        print(f"Tuile : {chemin}")
        s.tags(date_calcul=compteurs.get("date_calcul"))
        s.mesures({**compteurs, "produits_affiches": len(selection)})
        s.fichier(chemin, "pages")
        if args.ouvrir:
            pages.ouvrir(chemin)


if __name__ == "__main__":
    main()
