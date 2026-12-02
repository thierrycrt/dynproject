"""Ventes et CA des produits diffusés sur les N dernières semaines, avec et sans diffusion.

Usage :
  py scripts/analyse_diffusion.py
  py scripts/analyse_diffusion.py --semaines 26 --top 15
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, graphiques, indicateurs
from dynproject.chargement import charger_etoile, ecrire_csv


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--semaines", type=int, default=52, help="nombre de semaines analysées (défaut : 52)")
    p.add_argument("--top", type=int, default=10, help="produits dans le graphique (défaut : 10)")
    p.add_argument("--out", type=Path, default=config.DOSSIER_OUT)
    args = p.parse_args()

    tableau, s = indicateurs.synthese_diffusion_par_produit(charger_etoile(), args.semaines)

    print(f"Période : {s['periode']}")
    print(f"Diffusions : {s['nb_diffusions']}, produits concernés : {s['nb_produits']}")
    print(f"CA TTC des produits diffusés : {s['ca_produits_diffuses']:,.0f} € "
          f"({s['ca_produits_diffuses'] / s['ca_magasin']:.0%} du CA magasin {s['ca_magasin']:,.0f} €)")
    print(f"CA pendant les semaines de diffusion : {s['ca_pendant_diffusion']:,.0f} €")
    print(f"Ventes moyennes / produit / semaine : {s['qte_moy_diffusion']:.1f} en diffusion, "
          f"{s['qte_moy_hors_diffusion']:.1f} hors diffusion "
          f"({s['qte_moy_diffusion'] / s['qte_moy_hors_diffusion'] - 1:+.0%})")
    print("Attention : écart brut, ni la saisonnalité ni les promos ne sont neutralisées.")

    csv = ecrire_csv(tableau, args.out / "ventes_produits_diffusion.csv")
    png = graphiques.barres_top_diffusion(
        tableau, f"Top {args.top} produits diffusés (CA) : ventes hebdo moyennes avec et sans diffusion\n"
                 f"{s['periode']}", args.out / "top_produits_diffusion.png", args.top)
    print(f"Fichiers : {csv}\n           {png}")


if __name__ == "__main__":
    main()
