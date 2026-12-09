"""Réglages de l'API, lus dans les variables d'environnement (rien de secret dans le code).

  DYNPROJECT_API_CLES      clés API acceptées, séparées par des virgules, au moins 16 caractères chacune.
                           Obligatoire : sans elle, l'API refuse de démarrer. Pour générer une clé :
                             python -c "import secrets; print(secrets.token_urlsafe(32))"
  DYNPROJECT_MODE_DEMO     =1 : sans DYNPROJECT_API_CLES, accepte la clé de démonstration « demo-dynproject ».
                           Pour un usage local seulement : cette clé est publique (elle est écrite ici).
  DYNPROJECT_API_SIMULATION =1 : autorise aussi le lancement des scripts de simulation/ (ils réécrivent data/raw).
  DYNPROJECT_API_ORIGINES  origines autorisées à appeler l'API depuis un navigateur (CORS), séparées par des
                           virgules (défaut : le serveur de dev Angular et le front de démo)
"""
import logging
import os

log = logging.getLogger("dynproject.api")

CLE_DEMO = "demo-dynproject"
LONGUEUR_MIN_CLE = 16
ORIGINES_DEFAUT = "http://localhost:4200,http://localhost:5500"


class ReglageInvalide(RuntimeError):
    """Configuration dangereuse ou incomplète : l'API ne démarre pas."""


def _liste(variable: str, defaut: str = "") -> list[str]:
    return [x.strip() for x in os.environ.get(variable, defaut).split(",") if x.strip()]


def _active(variable: str) -> bool:
    return os.environ.get(variable, "").strip().lower() in ("1", "true", "oui", "yes")


def cles_api() -> list[str]:
    cles = _liste("DYNPROJECT_API_CLES")
    if not cles:
        if not _active("DYNPROJECT_MODE_DEMO"):
            raise ReglageInvalide(
                "DYNPROJECT_API_CLES n'est pas définie : l'API refuse de démarrer. Définissez une clé "
                "(python -c \"import secrets; print(secrets.token_urlsafe(32))\"), ou DYNPROJECT_MODE_DEMO=1 "
                f"pour accepter la clé publique « {CLE_DEMO} » sur un poste local.")
        log.warning("Mode démo : clé publique « %s » acceptée. À ne jamais utiliser hors d'une démo locale.", CLE_DEMO)
        return [CLE_DEMO]
    courtes = [c for c in cles if len(c) < LONGUEUR_MIN_CLE]
    if courtes:
        raise ReglageInvalide(f"DYNPROJECT_API_CLES : chaque clé doit faire au moins {LONGUEUR_MIN_CLE} caractères "
                              f"({len(courtes)} clé(s) trop courte(s)).")
    return cles


def simulation_autorisee() -> bool:
    return _active("DYNPROJECT_API_SIMULATION")


def origines_cors() -> list[str]:
    return _liste("DYNPROJECT_API_ORIGINES", ORIGINES_DEFAUT)
