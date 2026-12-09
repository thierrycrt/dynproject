"""Fiche HTML d'un emplacement (tête de gondole ou vitrine) : tous les produits qui y sont passés.

La page contient les indicateurs cumulés, un graphique en barres par produit (vendu vs référence
sans écran), l'occupation semaine par semaine, le tableau des diffusions et des points d'attention.

Un fichier par pharmacie : out/fiche_<emplacement>_<code>_<nom de la pharmacie>.html

Usage :
  python scripts/moy_fiche_emplacement.py --liste                 (têtes de gondole de PH01)
  python scripts/moy_fiche_emplacement.py --pharmacie PH02 --emplacement TG10 --ouvrir
  python scripts/moy_fiche_emplacement.py --pharmacie PH03 --tous (une page par tête de gondole)
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, pages, suivi
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile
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
    ajouter_option_pharmacie(p)
    args = p.parse_args()

    etoile = charger_etoile(args.pharmacie)
    print(f"Pharmacie : {etoile.libelle}")
    if args.liste:
        print(etoile.emplacements.to_string(index=False))
        return
    ids = list(etoile.emplacements["id_emplacement"]) if args.tous else (args.emplacements or [args.emplacement])
    with suivi.execution("moy_fiche_emplacement", pharmacie=args.pharmacie, emplacements=" ".join(ids),
                         nb_semaines=args.nb) as s:
        for id_emp in ids:
            try:
                f = fiche_emplacement(etoile, id_emp.upper(), args.nb)
            except KeyError as e:
                print(f"Ignoré : {e.args[0]}")
                continue
            k = f["kpi"]
            ecart = f"{k['ecart_reference_%']:+d} %" if k["ecart_reference_%"] is not None else "—"
            chemin = pages.page_emplacement(
                f, config.DOSSIER_OUT / f"fiche_{f['id_emplacement']}_{etoile.suffixe}.html", etoile.libelle)
            print(f"{f['id_emplacement']} {f['emplacement']['libelle']} : {k['nb_produits']} produits, "
                  f"{k['nb_diffusions']} diffusions, occupation {k['taux_occupation_%']} %, "
                  f"{k['qte_vendue']:,} unités, écart vs référence {ecart}\n  Page : {chemin}")
            s.mesures(k, prefixe=f"{f['id_emplacement']}/")
            s.fichier(chemin, "pages")
            if args.ouvrir:
                pages.ouvrir(chemin)


if __name__ == "__main__":
    main()
