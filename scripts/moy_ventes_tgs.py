"""Page HTML « ventes_TGs » : la performance de tout le parc d'écrans sur une seule page.

  - Perf globale du parc : évolution du CA, CA additionnel, évolution des volumes, références en hausse ;
  - Perf par écran (TG + vitrine) : campagnes, gain moyen, CA additionnel, rentabilité (tableau triable) ;
  - Perf mois par mois : CA additionnel empilé par écran.
Un sélecteur bascule entre 3, 6, 12 et 24 derniers mois (tout est calculé à l'avance).

Un fichier par pharmacie : out/ventes_TGs_<code>_<nom de la pharmacie>.html

Usage :
  python scripts/moy_ventes_tgs.py --ouvrir                      (PH01)
  python scripts/moy_ventes_tgs.py --pharmacie PH02 --ouvrir
  python scripts/moy_ventes_tgs.py --cout-semaine 150      (coût d'une semaine-produit à l'écran : hypothèse)
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, pages
from dynproject.chargement import ajouter_option_pharmacie, charger_etoile
from dynproject.parc import performance_parc

PERIODES = [("3 derniers mois", 13), ("6 derniers mois", 26), ("12 derniers mois", 52), ("24 derniers mois", 104)]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cout-semaine", type=float, default=config.COUT_SEMAINE_DIFFUSION,
                   help="coût d'une semaine de diffusion d'un produit, en € "
                        f"(défaut : {config.COUT_SEMAINE_DIFFUSION:g})")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la page dans le navigateur")
    ajouter_option_pharmacie(p)
    args = p.parse_args()

    etoile = charger_etoile(args.pharmacie)
    print(f"Pharmacie : {etoile.libelle}")
    perfs = []
    for libelle, nb in PERIODES:
        perf = performance_parc(etoile, nb, args.cout_semaine)
        perfs.append((libelle, perf))
        k = perf["kpi"]
        print(f"{libelle:17} CA additionnel {k['ca_additionnel']:>10,.0f} € ({k['evolution_ca_%']:+.1f} %) · "
              f"{k['nb_references_en_hausse']}/{k['nb_references']} références en hausse · "
              f"{k['nb_campagnes']} campagnes")
    print("\n12 derniers mois, par écran :")
    for _, r in perfs[2][1]["par_emplacement"].iterrows():
        print(f"  {r['id_emplacement']:6} {r['libelle'][:26]:<26} {r['nb_campagnes']:>3} campagnes  "
              f"gain {r['gain_moyen_%']:+6.1f} %  CA additionnel {r['ca_additionnel']:>9,.0f} €  "
              f"rentabilité x{r['rentabilite']:.1f}")
    chemin = pages.page_parc(perfs, config.DOSSIER_OUT / f"ventes_TGs_{etoile.suffixe}.html", pharmacie=etoile.libelle)
    print(f"\nPage : {chemin}")
    if args.ouvrir:
        pages.ouvrir(chemin)


if __name__ == "__main__":
    main()
