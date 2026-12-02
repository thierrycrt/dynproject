"""Fiche produit HTML interactive : ventes, diffusions et indicateurs d'un produit.

La page contient :
  - les indicateurs clés (CA, unités, diffusions, écart brut et écart à la référence, ruptures) ;
  - les ventes hebdomadaires avec les bandes de diffusion et la référence sans écran ;
  - les ventes mensuelles, semaines diffusées / autres semaines ;
  - le tableau des diffusions (emplacement, campagne, écart, promo, rupture) ;
  - les points d'attention pour l'interprétation, générés à partir des données.
Le détail s'affiche au survol de la souris.

Usage :
  py scripts/ventes_produit.py --produit PARA0013 --ouvrir
  py scripts/ventes_produit.py --produit PARA0081 --nb 104
  py scripts/ventes_produit.py --produits PARA0013 PARA0024 PARA0081 PARA0085   (une page par produit)
"""
import argparse
import sys
import webbrowser
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, graphiques, indicateurs
from dynproject.chargement import charger_etoile


def afficher_resume(fiche: dict) -> None:
    k, p = fiche["kpi"], fiche["produit"]
    serie = fiche["serie"]
    print(f"\n{fiche['code']} {p['libelle']} ({p['categorie']}, {p['marque']}) : "
          f"{len(serie)} semaines du {serie.index.min().date()} au {serie.index.max().date()}")
    print(f"  CA TTC {k['ca_ttc']:,.0f} € · {k['qte_vendue']:,} unités · "
          f"{k['nb_diffusions']} diffusions sur {k['nb_semaines_diffusion']} semaines")
    if k["nb_semaines_diffusion"]:
        print(f"  Ventes hebdo : {k['qte_moy_sem_diffusion']} en diffusion / {k['qte_moy_sem_hors_diffusion']} hors "
              f"(écart brut {k['ecart_brut_%']:+d} %) · écart vs référence sans écran : "
              + (f"{k['ecart_reference_%']:+d} %" if k["ecart_reference_%"] is not None else "indisponible"))
    for _, d in fiche["diffusions"].iterrows():
        ecart = f"{int(d['ecart_%']):+d} %" if d["ecart_%"] is not None and d["ecart_%"] == d["ecart_%"] else "—"
        print(f"    {d['date_debut'].date()} ({d['nb_semaines']} sem.) {d['emplacement']:<22} "
              f"vendu {d['qte_vendue']:>4}  écart {ecart}" + ("  promo" if d["promo"] else "")
              + ("  RUPTURE" if d["rupture"] else ""))
    if k["nb_semaines_rupture"]:
        print(f"  Ruptures : {k['nb_semaines_rupture']} semaines, {k['ventes_perdues']} ventes perdues")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    groupe = p.add_mutually_exclusive_group()
    groupe.add_argument("--produit", default="PARA0013", help="code produit (défaut : PARA0013)")
    groupe.add_argument("--produits", nargs="+", help="plusieurs codes : une page par produit")
    p.add_argument("--nb", type=int, default=52, help="nombre de semaines affichées (défaut : 52)")
    p.add_argument("--apres", type=int, default=config.SEMAINES_APRES_DIFFUSION,
                   help="semaines « après diffusion » colorées")
    p.add_argument("--out", type=Path, default=config.DOSSIER_OUT)
    p.add_argument("--ouvrir", action="store_true", help="ouvre la ou les pages dans le navigateur")
    args = p.parse_args()

    etoile = charger_etoile()
    codes = args.produits or [args.produit]
    for code in codes:
        try:
            etoile.libelle(code)
        except KeyError as e:
            print(f"Ignoré : {e.args[0]}")
            continue
        fiche = indicateurs.fiche_produit(etoile, code, args.nb, args.apres)
        afficher_resume(fiche)
        chemin = graphiques.page_html_produit(fiche, args.out / f"ventes_hebdo_{code}.html")
        print(f"  Page : {chemin.resolve()}")
        if args.ouvrir:
            webbrowser.open(chemin.resolve().as_uri())


if __name__ == "__main__":
    main()
