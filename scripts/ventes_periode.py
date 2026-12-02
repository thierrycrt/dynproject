"""Ventes par mois ou par semaine de chaque produit diffusé, avec et sans diffusion (barres empilées).

Usage :
  py scripts/ventes_periode.py                                  (12 derniers mois complets)
  py scripts/ventes_periode.py --affichage semaine              (52 dernières semaines)
  py scripts/ventes_periode.py --affichage semaine --nb 26 --produits PARA0013 PARA0085
  py scripts/ventes_periode.py --mesure ca_ttc --top 16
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

MODES = {"mois": {"nb": 12, "prefixe": "ventes_mensuelles_", "nom": "mensuelles"},
         "semaine": {"nb": 52, "prefixe": "ventes_hebdo_", "nom": "hebdomadaires"}}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--affichage", choices=list(MODES), default="mois")
    p.add_argument("--nb", type=int, default=None, help="nombre de périodes (défaut : 12 mois / 52 semaines)")
    p.add_argument("--produits", nargs="*", default=None, help="codes produit à afficher")
    p.add_argument("--top", type=int, default=12, help="sans --produits : nb de meilleures ventes affichées")
    p.add_argument("--mesure", choices=["qte_vendue", "ca_ttc"], default="qte_vendue")
    p.add_argument("--out", type=Path, default=config.DOSSIER_OUT)
    args = p.parse_args()
    mode = MODES[args.affichage]
    nb = args.nb or mode["nb"]
    pre = args.out / mode["prefixe"]

    detail, texte, codes = indicateurs.ventes_par_periode(charger_etoile(), args.affichage, nb)
    print(f"Affichage par {args.affichage} : {texte}, {len(codes)} produits diffusés")
    tot = detail[["qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion",
                  "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion"]].sum()
    print(f"Sans diffusion : {tot.iloc[0]:,.0f} unités, {tot.iloc[2]:,.0f} € TTC")
    print(f"Avec diffusion : {tot.iloc[1]:,.0f} unités, {tot.iloc[3]:,.0f} € TTC")

    # CSV
    fmt = "%Y-%m" if args.affichage == "mois" else "%Y-%m-%d"
    ecrire_csv(detail.assign(periode=detail["periode"].dt.strftime(fmt)), Path(f"{pre}diffusion.csv"))

    # Graphique global
    cumul = indicateurs.cumul_par_periode(detail)
    graphiques.graphique_global(
        cumul, args.mesure, args.affichage,
        f"Ventes {mode['nom']} des {len(codes)} produits diffusés, avec et sans diffusion ({texte})",
        Path(f"{pre}global.png"))

    # Grille par produit
    if args.produits:
        selection = [c for c in args.produits if c in set(codes)]
        absents = sorted(set(args.produits) - set(selection))
        if absents:
            print(f"Ignorés (pas diffusés sur la période ou inconnus) : {', '.join(absents)}")
    else:
        selection = (detail.groupby("code_produit")[f"{args.mesure}_total"].sum()
                     .nlargest(args.top).index.tolist())
    if not selection:
        raise SystemExit("Aucun produit à afficher.")
    graphiques.grille_produits(
        detail, selection, args.mesure, args.affichage,
        f"Ventes {mode['nom']} par produit, avec et sans diffusion\n"
        f"{graphiques.UNITES[args.mesure]} — {texte}", Path(f"{pre}par_produit.png"))

    print(f"Fichiers : {pre.name}diffusion.csv, {pre.name}global.png, {pre.name}par_produit.png "
          f"dans {args.out}")


if __name__ == "__main__":
    main()
