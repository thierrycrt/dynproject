"""Calculs longs (risque de rupture Monte-Carlo) exécutés en tâche de fond.

Le client demande un calcul (POST, réponse 202 immédiate avec un identifiant), puis interroge son état
(GET) jusqu'à « termine » ou « echec ». Les calculs sont gardés en mémoire : ils disparaissent au
redémarrage de l'API. Un seul calcul tourne à la fois (les suivants attendent leur tour).
Suffisant pour une démo ; en production, on passerait à une file de tâches (Celery, RQ...).
"""
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import schemas as s
from . import services

MAX_CALCULS_GARDES = 50

_executeur = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calcul-rupture")
_verrou = threading.Lock()
_calculs: dict[str, s.CalculRupture] = {}


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _mettre_a_jour(id_calcul: str, **changements) -> None:
    with _verrou:
        _calculs[id_calcul] = _calculs[id_calcul].model_copy(update=changements)


def _executer(id_calcul: str) -> None:
    c = _calculs[id_calcul]
    _mettre_a_jour(id_calcul, statut=s.StatutCalcul.en_cours)
    try:
        resultat = services.calculer_risques(c.code_pharmacie.value, c.methode.value, c.nb_simulations)
        _mettre_a_jour(id_calcul, statut=s.StatutCalcul.termine, resultat=resultat, termine_le=_maintenant())
    except Exception as err:          # toute erreur est rendue au client dans le calcul
        _mettre_a_jour(id_calcul, statut=s.StatutCalcul.echec, erreur=str(err), termine_le=_maintenant())


def lancer(code_pharmacie: str, demande: s.DemandeCalculRupture) -> s.CalculRupture:
    c = s.CalculRupture(id_calcul=uuid.uuid4().hex, code_pharmacie=code_pharmacie, statut=s.StatutCalcul.en_attente,
                        methode=demande.methode, nb_simulations=demande.nb_simulations,
                        demande_le=_maintenant(), termine_le=None, erreur=None, resultat=None)
    with _verrou:
        if len(_calculs) >= MAX_CALCULS_GARDES:          # on oublie les plus anciens calculs finis
            finis = [k for k, v in _calculs.items() if v.statut in (s.StatutCalcul.termine, s.StatutCalcul.echec)]
            for k in finis[: len(_calculs) - MAX_CALCULS_GARDES + 1]:
                del _calculs[k]
        _calculs[c.id_calcul] = c
    _executeur.submit(_executer, c.id_calcul)
    return c


def lire(id_calcul: str) -> s.CalculRupture:
    with _verrou:
        if id_calcul not in _calculs:
            raise services.Introuvable(f"Calcul inconnu : {id_calcul} (les calculs sont perdus au redémarrage)")
        return _calculs[id_calcul]
