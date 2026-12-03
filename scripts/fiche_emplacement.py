"""Fiche HTML d'un emplacement (tête de gondole ou vitrine) : tous les produits qui y sont passés.

La page contient les indicateurs cumulés, un graphique en barres par produit (vendu vs référence
sans écran), l'occupation semaine par semaine, le tableau des diffusions et des points d'attention.

Usage :
  python scripts/fiche_emplacement.py --liste                 (emplacements disponibles)
  python scripts/fiche_emplacement.py --emplacement TG10 --ouvrir
  python scripts/fiche_emplacement.py --tous                  (une page par emplacement)
"""
import argparse
import sys
import webbrowser
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, pages
from dynproject.chargement import charger_etoile
from dynproject.emplacement import fiche_emplacement


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--emplacement", default="TG10", help="id de l'emplacement (défaut : TG10)")
    g.add_argument("--emplacements", nargs="+", help="plusieurs ids : une page par emplacement")
    g.add_argument("--tous", action="store_true", help="une page pour chaque emplacement")
    g.add_argument("--liste", action="store_true", help="affiche les emplacements et s'arrête")
    p.add_argument("--nb", type=int, default=52, help="nombre de semaines analysées (défaut : 52)")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la ou les pages dans le navigateur")
    args = p.parse_args()

    etoile = charger_etoile()
    if args.liste:
        print(etoile.emplacements.to_string(index=False))
        return
    ids = list(etoile.emplacements["id_emplacement"]) if args.tous else (args.emplacements or [args.emplacement])
    for id_emp in ids:
        try:
            f = fiche_emplacement(etoile, id_emp.upper(), args.nb)
        except KeyError as e:
            print(f"Ignoré : {e.args[0]}")
            continue
        k = f["kpi"]
        ecart = f"{k['ecart_reference_%']:+d} %" if k["ecart_reference_%"] is not None else "—"
        chemin = pages.page_emplacement(f, config.DOSSIER_OUT / f"fiche_{f['id_emplacement']}.html")
        print(f"{f['id_emplacement']} {f['emplacement']['libelle']} : {k['nb_produits']} produits, "
              f"{k['nb_diffusions']} diffusions, occupation {k['taux_occupation_%']} %, "
              f"{k['qte_vendue']:,} unités, écart vs référence {ecart}\n  Page : {chemin}")
        if args.ouvrir:
            webbrowser.open(chemin.resolve().as_uri())


if __name__ == "__main__":
    main()
