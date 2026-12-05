"""Regénère tout le projet en une commande, dans l'ordre : données -> pages -> prévision -> rupture -> tuile.

Chaque étape lance le script correspondant ; à la première erreur, tout s'arrête.

Usage :
  python scripts/tout.py
  python scripts/tout.py --rapide          (prévision sans l'importance des variables)
  python scripts/tout.py --sans-prevision  (saute la prévision, l'étape la plus longue)
  python scripts/tout.py --ouvrir          (ouvre la page du parc et la tuile à la fin)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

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
    p.add_argument("--rapide", action="store_true", help="prévision sans l'importance des variables")
    p.add_argument("--sans-prevision", action="store_true", help="saute la prévision de la demande")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la page du parc et la tuile à la fin")
    args = p.parse_args()
    ouvrir = ["--ouvrir"] if args.ouvrir else []

    debut = time.perf_counter()
    lancer("1. Schéma en étoile", "build_star.py")
    lancer("2. Fiche produit", "moy_ventes_produit.py")
    lancer("3. Fiches emplacement", "moy_fiche_emplacement.py", "--tous")
    lancer("4. Page du parc d'écrans", "moy_ventes_tgs.py", *ouvrir)
    if not args.sans_prevision:
        lancer("5. Prévision de la demande", "predic_ventes.py", *(["--rapide"] if args.rapide else []))
    lancer("6. Risque de rupture", "risque_rupture.py")
    lancer("7. Tuile d'accueil", "generer_tuile.py", *ouvrir)
    print(f"\nTout est à jour en {time.perf_counter() - debut:.0f} s.")


if __name__ == "__main__":
    main()
