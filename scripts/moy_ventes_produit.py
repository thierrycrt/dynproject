"""Fiche produit HTML : ventes hebdomadaires, diffusions et indicateurs d'un produit.

La page contient les indicateurs clés, les ventes semaine par semaine (bandes de diffusion et
référence sans écran), les ventes mensuelles, le tableau des diffusions et des points d'attention.
Le détail s'affiche au survol de la souris.

Un fichier par pharmacie : out/ventes_hebdo_<produit>_<code>_<nom de la pharmacie>.html

Usage :
  python scripts/moy_ventes_produit.py --ouvrir                       (PH01, produit le plus diffusé)
  python scripts/moy_ventes_produit.py --pharmacie PH02 --produit PARA0013 --ouvrir
  python scripts/moy_ventes_produit.py --pharmacie PH03 --produits PARA0005 PARA0060 --nb 104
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
from dynproject.produit import fiche_produit


def resume(f: dict) -> str:
    k, p, s = f["kpi"], f["produit"], f["serie"]
    ecart = f"{k['ecart_reference_%']:+d} %" if k["ecart_reference_%"] is not None else "—"
    return (f"{f['code']} {p['libelle']} ({p['categorie']}) · {s.index.min().date()} -> {s.index.max().date()}\n"
            f"  {k['qte_vendue']:,} unités · {k['ca_ttc']:,.0f} € TTC · {k['nb_diffusions']} diffusions "
            f"({k['nb_semaines_diffusion']} semaines) · écart vs référence {ecart} · "
            f"{k['nb_semaines_rupture']} semaines en rupture")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--produit", help="code produit (défaut : le produit le plus diffusé de la pharmacie)")
    g.add_argument("--produits", nargs="+", help="plusieurs codes : une page par produit")
    p.add_argument("--nb", type=int, default=52, help="nombre de semaines affichées (défaut : 52)")
    p.add_argument("--apres", type=int, default=config.SEMAINES_APRES_DIFFUSION,
                   help="semaines « après diffusion » colorées")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la ou les pages dans le navigateur")
    ajouter_option_pharmacie(p)
    args = p.parse_args()

    etoile = charger_etoile(args.pharmacie)
    print(f"Pharmacie : {etoile.libelle}")
    codes = args.produits or [args.produit or etoile.produit_le_plus_diffuse()]
    with suivi.execution("moy_ventes_produit", pharmacie=args.pharmacie, produits=" ".join(codes),
                         nb_semaines=args.nb, semaines_apres=args.apres) as s:
        for code in codes:
            try:
                fiche = fiche_produit(etoile, code.upper(), args.nb, args.apres)
            except KeyError as e:
                print(f"Ignoré : {e.args[0]}")
                continue
            chemin = pages.page_produit(
                fiche, config.DOSSIER_OUT / f"ventes_hebdo_{fiche['code']}_{etoile.suffixe}.html", etoile.libelle)
            print(resume(fiche) + f"\n  Page : {chemin}")
            s.mesures(fiche["kpi"], prefixe=f"{fiche['code']}/")
            s.fichier(chemin, "pages")
            if args.ouvrir:
                pages.ouvrir(chemin)


if __name__ == "__main__":
    main()
