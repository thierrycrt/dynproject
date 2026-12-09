"""Construit le schéma en étoile des 3 pharmacies (data/raw/3PH_historique5ans -> data/processed)
et vérifie son intégrité.

Écrit la base SQLite data/processed/dynamics.db (utilisée par tous les scripts) et une copie CSV.
Les scripts d'analyse lisent ensuite la pharmacie demandée (option --pharmacie).

Usage :
  python scripts/build_star.py
"""
import sys
import time
from pathlib import Path

try:
    import dynproject  # noqa: F401  (installé avec : pip install -e .)
except ModuleNotFoundError:  # sinon : on ajoute le dossier src/ du projet au chemin de recherche
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dynproject import config, etl, suivi


def main() -> None:
    debut = time.perf_counter()
    with suivi.execution("build_star", sources=config.DOSSIER_SOURCES.name) as s:
        tables, controles = etl.construire_etoile()
        for libelle, ok in controles.items():
            print(("OK     " if ok else "ÉCHEC  ") + libelle)
        s.dictionnaire(controles, "controles.json")
        nb_ok = sum(controles.values())
        s.mesures({"controles_ok": nb_ok, "controles_echec": len(controles) - nb_ok})
        if not all(controles.values()):
            raise SystemExit("Contrôles en échec : tables non exportées.")
        base = etl.exporter(tables)
        for nom, t in tables.items():
            print(f"{nom:20s} {len(t):9,d} lignes x {t.shape[1]:2d} colonnes")
        s.mesures({nom: len(t) for nom, t in tables.items()}, prefixe="lignes/")
        ph = tables["dim_pharmacie"]
        print("Pharmacies  : " + " · ".join(f"{c} {n} ({t})"
                                           for c, n, t in zip(ph["code_pharmacie"], ph["nom"], ph["type"])))
        print(f"Base SQLite : {base}")
        print(f"CSV         : {config.DOSSIER_PROCESSED}")
        print(f"Durée       : {time.perf_counter() - debut:.0f} s")


if __name__ == "__main__":
    main()
