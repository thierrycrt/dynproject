"""Construit le schéma en étoile (data/raw -> data/processed) et vérifie son intégrité.

Écrit la base SQLite data/processed/dynamics.db (utilisée par tous les scripts) et une copie CSV.

Usage :
  python scripts/build_star.py
"""
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401  (installé avec : pip install -e .)
except ModuleNotFoundError:  # sinon : on ajoute le dossier src/ du projet au chemin de recherche
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, etl


def main() -> None:
    tables, controles = etl.construire_etoile()
    for libelle, ok in controles.items():
        print(("OK     " if ok else "ÉCHEC  ") + libelle)
    if not all(controles.values()):
        raise SystemExit("Contrôles en échec : tables non exportées.")
    base = etl.exporter(tables)
    for nom, t in tables.items():
        print(f"{nom:20s} {len(t):7,d} lignes x {t.shape[1]:2d} colonnes")
    print(f"Base SQLite : {base}")
    print(f"CSV         : {config.DOSSIER_PROCESSED}")


if __name__ == "__main__":
    main()
