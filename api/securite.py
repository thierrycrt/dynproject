"""Authentification par clé API, transmise dans l'en-tête HTTP « X-API-Key ».

La comparaison se fait en temps constant (secrets.compare_digest) pour ne rien révéler de la clé.
Swagger (/docs) affiche un bouton « Authorize » pour saisir la clé.
"""
import secrets
from functools import lru_cache

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from . import reglages

ENTETE = "X-API-Key"
_schema = APIKeyHeader(name=ENTETE, auto_error=False,
                       description="Clé API fournie par l'équipe dynproject (variable DYNPROJECT_API_CLES)")


@lru_cache(maxsize=1)
def cles_acceptees() -> tuple[str, ...]:
    """Les clés acceptées, lues une fois. Lève reglages.ReglageInvalide si la configuration est dangereuse."""
    return tuple(reglages.cles_api())


def verifier_cle(cle: str | None = Security(_schema)) -> str:
    if cle and any(secrets.compare_digest(cle.encode(), c.encode()) for c in cles_acceptees()):
        return cle
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=f"Clé API absente ou invalide (en-tête {ENTETE})",
                        headers={"WWW-Authenticate": "ApiKey"})
