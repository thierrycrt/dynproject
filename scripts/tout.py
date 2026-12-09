"""Regénère tout le projet en une commande : schéma en étoile, puis pour chaque pharmacie
pages -> prévision -> rupture -> tuile.

Le schéma en étoile (les 3 pharmacies) est construit une seule fois ; chaque étape d'analyse est ensuite
lancée avec --pharmacie. Chaque fichier produit porte le code et le nom de sa pharmacie
(ex. out/ventes_TGs_PH01_Pharmacie_du_Centre.html). À la première erreur, tout s'arrête.

Suivi MLflow : tout.py ouvre une exécution dans l'expérience dynproject/tout (durée de chaque étape) et
transmet son identifiant aux scripts lancés (tag « lot ») : dans l'interface MLflow, filtrer avec
tags.lot = '<identifiant>' retrouve toutes les exécutions d'une même regénération.

Usage :
  python scripts/tout.py                              (les 3 pharmacies)
  python scripts/tout.py --pharmacie PH01 PH02        (seulement ces pharmacies)
  python scripts/tout.py --rapide                     (prévision sans l'importance des variables)
  u             (saute la prévision, l'étape la plus longue)
  python scripts/tout.py --sans-build                 (garde la base déjà construite)
  python scripts/tout.py --ouvrir                     (ouvre la page du parc et la tuile de chaque pharmacie)
"""
import argparse
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import suivi
from dynproject.chargement import ajouter_option_pharmacie

DOSSIER_SCRIPTS = Path(__file__).resolve().parent


def lancer(titre: str, script: str, *options: str, env: dict | None = None) -> float:
    """Lance un script ; rend sa durée en secondes."""
    print(f"\n{'=' * 78}\n{titre}  ->  python scripts/{script} {' '.join(options)}\n{'=' * 78}", flush=True)
    debut = time.perf_counter()
    r = subprocess.run([sys.executable, str(DOSSIER_SCRIPTS / script), *options], env=env)
    if r.returncode != 0:
        raise SystemExit(f"\nÉchec de l'étape « {titre} » (code {r.returncode}) : arrêt.")
    duree = time.perf_counter() - debut
    print(f"-> {titre} : {duree:.1f} s", flush=True)
    return duree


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
    with suivi.execution("tout", pharmacies=" ".join(args.pharmacie), rapide=args.rapide,
                         sans_prevision=args.sans_prevision, sans_build=args.sans_build) as s:
        lot = s.id or uuid.uuid4().hex                  # relie les exécutions MLflow des scripts lancés
        s.tags(lot=lot)
        env = {**os.environ, suivi.VARIABLE_LOT: lot}
        print(f"Lot : {lot}")
        if not args.sans_build:
            s.mesures({"build_star_s": lancer("Schéma en étoile (3 pharmacies)", "build_star.py", env=env)})
        for ph in args.pharmacie:
            o = ["--pharmacie", ph]
            etapes = [("1. Fiche produit", "moy_ventes_produit.py", o),
                      ("2. Fiches têtes de gondole", "moy_fiche_emplacement.py", ["--tous", *o]),
                      ("3. Page du parc d'écrans", "moy_ventes_tgs.py", [*o, *ouvrir])]
            if not args.sans_prevision:
                etapes.append(("4. Prévision de la demande", "predic_ventes.py",
                               [*o, *(["--rapide"] if args.rapide else [])]))
            etapes += [("5. Risque de rupture", "risque_rupture.py", o),
                       ("6. Tuile d'accueil", "generer_tuile.py", [*o, *ouvrir])]
            for titre, script, options in etapes:
                duree = lancer(f"{ph} · {titre}", script, *options, env=env)
                s.mesures({f"{Path(script).stem}_s": duree}, prefixe=f"{ph}/")
    print(f"\nTout est à jour en {time.perf_counter() - debut:.0f} s ({', '.join(args.pharmacie)}).")


if __name__ == "__main__":
    main()
