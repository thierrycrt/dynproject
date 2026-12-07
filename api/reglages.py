"""Réglages de l'API, lus dans les variables d'environnement (rien de secret dans le code).

  DYNPROJECT_API_CLES      clés API acceptées, séparées par des virgules
                           (absente : clé de démonstration « demo-dynproject », pour un usage local seulement)
  DYNPROJECT_API_ORIGINES  origines autorisées à appeler l'API depuis un navigateur (CORS), séparées par des
                           virgules (défaut : le serveur de dev Angular et le front de démo)
"""
import logging
import os

log = logging.getLogger("dynproject.api")

CLE_DEMO = "demo-dynproject"
ORIGINES_DEFAUT = "http://localhost:4200,http://localhost:5500"


def _liste(variable: str, defaut: str = "") -> list[str]:
    return [x.strip() for x in os.environ.get(variable, defaut).split(",") if x.strip()]


def cles_api() -> list[str]:
    cles = _liste("DYNPROJECT_API_CLES")
    if not cles:
        log.warning("DYNPROJECT_API_CLES non définie : clé de démonstration « %s » acceptée. "
                    "À ne jamais utiliser hors d'une démo locale.", CLE_DEMO)
        return [CLE_DEMO]
    return cles


def origines_cors() -> list[str]:
    return _liste("DYNPROJECT_API_ORIGINES", ORIGINES_DEFAUT)
