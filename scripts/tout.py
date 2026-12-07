"""Regénère tout le projet en une commande : schéma en étoile, puis pour chaque pharmacie
pages -> prévision -> rupture -> tuile.

Le schéma en étoile (les 3 pharmacies) est construit une seule fois ; chaque étape d'analyse est ensuite
lancée avec --pharmacie. Chaque fichier produit porte le code et le nom de sa pharmacie
(ex. out/ventes_TGs_PH01_Pharmacie_du_Centre.html). À la première erreur, tout s'arrête.

Usage :
  python scripts/tout.py                              (les 3 pharmacies)
  python scripts/tout.py --pharmacie PH01 PH02        (seulement ces pharmacies)
  python scripts/tout.py --rapide                     (prévision sans l'importance des variables)
  python scripts/tout.py --sans-prevision             (saute la prévision, l'étape la plus longue)
  python scripts/tout.py --sans-build                 (garde la base déjà construite)
  python scripts/tout.py --ouvrir                     (ouvre la page du parc et la tuile de chaque pharmacie)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject.chargement import ajouter_option_pharmacie

DOSSIER_SCRIPTS = Path(__file__).resolve().parent


def lancer(titre: str, script: str, *options: str) -> None:
    print(f"\n{'=' * 78}\n{titre}  ->  python scripts/{script} {' '.join(options)}\n{'=' * 78}", flush=True)
    debut = time.perf_counter()
    r = subprocess.run([sys.executable, str(DOSSIER_SCRIPTS / script), *options])
    if r.returncode != 0:
        raise SystemExit(f"\nÉchec de l'étape « {titre} » (code {r.returncode}) : arrêt.")
    print(f"-> {titre} : {time.perf_counter() - debut:.1f} s", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ajouter_option_pharmacie(p, plusieurs=True)
    p.add_argument("--rapide", action="store_true", help="prévision sans l'importance des variables")
    p.add_argument("--sans-prevision", action="store_true", help="saute la prévision de la demande")
    p.add_argument("--sans-build", action="store_true", help="ne reconstruit pas le schéma en étoile")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la page du parc et la tuile à la fin")
    args = p.parse_args()
    ouvrir = ["--ouvrir"] if args.ouvrir else []

    debut = time.perf_counter()
    if not args.sans_build:
        lancer("Schéma en étoile (3 pharmacies)", "build_star.py")
    for ph in args.pharmacie:
        o = ["--pharmacie", ph]
        lancer(f"{ph} · 1. Fiche produit", "moy_ventes_produit.py", *o)
        lancer(f"{ph} · 2. Fiches têtes de gondole", "moy_fiche_emplacement.py", "--tous", *o)
        lancer(f"{ph} · 3. Page du parc d'écrans", "moy_ventes_tgs.py", *o, *ouvrir)
        if not args.sans_prevision:
            lancer(f"{ph} · 4. Prévision de la demande", "predic_ventes.py", *o, *(["--rapide"] if args.rapide else []))
        lancer(f"{ph} · 5. Risque de rupture", "risque_rupture.py", *o)
        lancer(f"{ph} · 6. Tuile d'accueil", "generer_tuile.py", *o, *ouvrir)
    print(f"\nTout est à jour en {time.perf_counter() - debut:.0f} s ({', '.join(args.pharmacie)}).")


if __name__ == "__main__":
    main()
