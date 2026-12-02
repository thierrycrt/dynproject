"""Construit le schéma en étoile (data/raw -> data/processed) et vérifie son intégrité.

Usage :
  py scripts/build_star.py
  py scripts/build_star.py --historique autre.csv --tg autre_tg.txt --out autre_dossier
"""
import argparse
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401  (installé avec : pip install -e .)
except ModuleNotFoundError:  # sinon : on utilise le dossier src/ du projet
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, etl


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--historique", type=Path, default=config.FICHIER_HISTORIQUE)
    p.add_argument("--tg", type=Path, default=config.FICHIER_TG_COMPACT)
    p.add_argument("--out", type=Path, default=config.DOSSIER_PROCESSED)
    args = p.parse_args()

    tables, controles = etl.construire_etoile(args.historique, args.tg)
    for libelle, ok in controles.items():
        print(("OK     " if ok else "ÉCHEC  ") + libelle)
    if not all(controles.values()):
        raise SystemExit("Contrôles en échec : tables non exportées.")

    etl.exporter(tables, args.out)
    for nom, t in tables.items():
        print(f"{nom:20s} {len(t):6d} lignes x {t.shape[1]:2d} colonnes")
    print(f"Tables écrites dans {args.out}")


if __name__ == "__main__":
    main()
