"""Écrit le contrat OpenAPI de l'API dans docs/api/openapi.json (sans lancer le serveur).

Ce fichier est celui que les équipes Java et Angular donnent à openapi-generator. Le régénérer et le
versionner à chaque changement de l'API permet de voir dans git ce qui a changé pour les clients.

Usage (depuis la racine du projet) : python -m api.exporter_openapi
"""
import json
from pathlib import Path

from api.main import app

SORTIE = Path(__file__).resolve().parents[1] / "docs" / "api" / "openapi.json"


def main() -> None:
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Contrat écrit : {SORTIE}")


if __name__ == "__main__":
    main()
