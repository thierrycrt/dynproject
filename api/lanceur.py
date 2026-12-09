"""Lancer les scripts du projet (scripts/ et simulation/) depuis l'API, et suivre leur exécution.

Sécurité, car lancer un programme à distance est sensible :
  - seuls les fichiers .py des dossiers listés dans DOSSIERS peuvent être lancés ; simulation/ réécrit data/raw :
    elle n'est proposée que si DYNPROJECT_API_SIMULATION=1 (liste blanche relue à chaque
    appel : un nouveau script apparaît tout seul) ; leur nom est vérifié, aucun chemin n'est accepté ;
  - le script est lancé avec l'interpréteur Python de l'API, sans shell : les arguments sont découpés comme dans
    un terminal (shlex) mais aucun caractère n'est interprété (pas de ; | > $...) ;
  - un script sans argparse n'accepte aucun argument, et son aide est lue dans sa docstring, sans le lancer ;
  - un seul script tourne à la fois (ils écrivent dans les mêmes fichiers), les suivants attendent ;
  - durée limitée (DYNPROJECT_DUREE_MAX_SCRIPT, en secondes, défaut 3600) ; toutes les routes exigent la clé API.
"""
import ast
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from dynproject import config

from . import reglages, services
from . import schemas as s

RACINE = config.RACINE
DOSSIERS = {
    "scripts": None,
    "simulation": "Régénère les données brutes (data/raw) : relancez ensuite scripts/build_star.py.",
}
NOM_VALIDE = re.compile(r"^[A-Za-z0-9_]+$")
JOURNAL_MAX = 200_000                     # caractères gardés (la fin du journal)
ARGUMENTS_MAX = 1_000
EXECUTIONS_GARDEES = 50
DUREE_MAX = int(os.environ.get("DYNPROJECT_DUREE_MAX_SCRIPT", "3600"))

_executeur = ThreadPoolExecutor(max_workers=1, thread_name_prefix="script")
_verrou = threading.Lock()
_executions: dict[str, dict] = {}         # état interne, converti en schemas.Execution à la lecture
_processus: dict[str, subprocess.Popen] = {}


class ArgumentsInvalides(ValueError):
    """Arguments refusés -> 422."""


# ---------- Découverte des scripts ----------
def _dossiers() -> dict:
    """Les dossiers autorisés maintenant (simulation/ seulement avec DYNPROJECT_API_SIMULATION=1)."""
    return {d: a for d, a in DOSSIERS.items() if d != "simulation" or reglages.simulation_autorisee()}


def _chemin(dossier: str, nom: str) -> Path:
    if dossier not in _dossiers() or not NOM_VALIDE.match(nom):
        raise services.Introuvable(f"Script inconnu : {dossier}/{nom}")
    chemin = RACINE / dossier / f"{nom}.py"
    if not chemin.is_file():
        raise services.Introuvable(f"Script inconnu : {dossier}/{nom}")
    return chemin


def _analyser(chemin: Path) -> tuple[str, bool]:
    """(docstring, utilise argparse) lus dans le code source, sans exécuter le script."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    argparse_ = any(isinstance(n, ast.Import) and any(a.name == "argparse" for a in n.names)
                    or isinstance(n, ast.ImportFrom) and n.module == "argparse" for n in ast.walk(arbre))
    return (ast.get_docstring(arbre) or "").strip(), argparse_


def lister() -> list[s.ScriptInfo]:
    scripts = []
    for dossier, avertissement in _dossiers().items():
        for chemin in sorted((RACINE / dossier).glob("*.py")):
            if not NOM_VALIDE.match(chemin.stem) or chemin.stem.startswith("_"):
                continue
            doc, avec_arguments = _analyser(chemin)
            scripts.append(s.ScriptInfo(
                dossier=dossier, nom=chemin.stem, chemin=f"{dossier}/{chemin.name}",
                titre=doc.splitlines()[0] if doc else chemin.stem, description=doc,
                accepte_arguments=avec_arguments, avertissement=avertissement))
    return scripts


_aides: dict[tuple[str, float], str] = {}


def aide(dossier: str, nom: str) -> s.AideScript:
    """Le texte de « python script.py -h » (gardé en mémoire tant que le fichier ne change pas)."""
    chemin = _chemin(dossier, nom)
    doc, avec_arguments = _analyser(chemin)
    if not avec_arguments:
        return s.AideScript(dossier=dossier, nom=nom, accepte_arguments=False,
                            texte=f"{doc}\n\n(Ce script n'accepte pas d'arguments.)".strip())
    cle = (str(chemin), chemin.stat().st_mtime)
    if cle not in _aides:
        r = subprocess.run([sys.executable, str(chemin), "-h"], cwd=RACINE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, env=_environnement())
        _aides[cle] = (r.stdout or r.stderr).strip()
    return s.AideScript(dossier=dossier, nom=nom, accepte_arguments=True, texte=_aides[cle])


# ---------- Exécution ----------
def _environnement() -> dict:
    return {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _fichiers_produits(depuis: float) -> list[s.FichierProduit]:
    """Les fichiers de out/ créés ou modifiés pendant l'exécution."""
    sortie = config.DOSSIER_OUT
    if not sortie.exists():
        return []
    fichiers = [f for f in sortie.rglob("*") if f.is_file() and f.stat().st_mtime >= depuis - 1]
    return [s.FichierProduit(chemin=f.relative_to(sortie).as_posix(), taille=f.stat().st_size,
                             url=f"/api/v1/sorties/{f.relative_to(sortie).as_posix()}")
            for f in sorted(fichiers)]


def _executer(id_execution: str) -> None:
    e = _executions[id_execution]
    debut = time.time()
    with _verrou:
        if e.get("arret_demande"):                # annulée pendant qu'elle attendait son tour
            return
        e.update(statut=s.StatutExecution.en_cours, debut_le=_maintenant())
    try:
        proc = subprocess.Popen([sys.executable, "-u", str(RACINE / e["script"]), *e["arguments"]],
                                cwd=RACINE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=_environnement())
    except OSError as err:
        with _verrou:
            e.update(statut=s.StatutExecution.echec, journal=str(err), termine_le=_maintenant())
        return
    with _verrou:
        _processus[id_execution] = proc
    minuterie = threading.Timer(DUREE_MAX, proc.kill)
    minuterie.start()
    try:
        for ligne in proc.stdout:                 # journal lu au fil de l'eau : visible pendant l'exécution
            with _verrou:
                e["journal"] += ligne
                if len(e["journal"]) > JOURNAL_MAX:
                    e["journal"], e["journal_tronque"] = e["journal"][-JOURNAL_MAX:], True
        code = proc.wait()
    finally:
        minuterie.cancel()
        with _verrou:
            _processus.pop(id_execution, None)
    expire = time.time() - debut >= DUREE_MAX
    statut = (s.StatutExecution.interrompu if expire or e.get("arret_demande")
              else s.StatutExecution.termine if code == 0 else s.StatutExecution.echec)
    with _verrou:
        e.update(statut=statut, code_retour=code, termine_le=_maintenant(), duree_s=round(time.time() - debut, 1),
                 fichiers_produits=_fichiers_produits(debut))
    services.vider_cache()                        # un script a pu reconstruire la base ou les résultats


def lancer(dossier: str, nom: str, demande: s.DemandeExecution) -> s.Execution:
    chemin = _chemin(dossier, nom)
    if len(demande.arguments) > ARGUMENTS_MAX:
        raise ArgumentsInvalides(f"Arguments trop longs (au plus {ARGUMENTS_MAX} caractères)")
    try:
        arguments = shlex.split(demande.arguments)
    except ValueError as err:
        raise ArgumentsInvalides(f"Arguments illisibles : {err}") from err
    if arguments and not _analyser(chemin)[1]:
        raise ArgumentsInvalides(f"{dossier}/{nom}.py n'accepte pas d'arguments")
    id_execution = uuid.uuid4().hex
    with _verrou:
        if len(_executions) >= EXECUTIONS_GARDEES:            # on oublie les plus anciennes exécutions finies
            finies = [k for k, v in _executions.items() if v["termine_le"]]
            for k in finies[: len(_executions) - EXECUTIONS_GARDEES + 1]:
                del _executions[k]
        _executions[id_execution] = {
            "id_execution": id_execution, "script": f"{dossier}/{nom}.py", "arguments": arguments,
            "statut": s.StatutExecution.en_attente, "code_retour": None, "demande_le": _maintenant(),
            "debut_le": None, "termine_le": None, "duree_s": None, "journal": "", "journal_tronque": False,
            "fichiers_produits": [],
        }
    _executeur.submit(_executer, id_execution)
    return lire(id_execution)


def arreter(id_execution: str) -> s.Execution:
    """Arrête une exécution en cours (ou annule une exécution en attente)."""
    with _verrou:
        e = _executions.get(id_execution)
        if e is None:
            raise services.Introuvable(f"Exécution inconnue : {id_execution}")
        e["arret_demande"] = True
        proc = _processus.get(id_execution)
        if e["statut"] == s.StatutExecution.en_attente:
            e.update(statut=s.StatutExecution.interrompu, termine_le=_maintenant())
    if proc is not None:
        proc.kill()                               # le statut passe à « interrompu » à la fin de _executer
    return lire(id_execution)


def lire(id_execution: str, avec_journal: bool = True) -> s.Execution:
    with _verrou:
        e = _executions.get(id_execution)
        if e is None:
            raise services.Introuvable(f"Exécution inconnue : {id_execution} (perdue au redémarrage de l'API)")
        donnees = {k: v for k, v in e.items() if k in s.Execution.model_fields}
    if not avec_journal:
        donnees["journal"] = ""
    return s.Execution(**donnees)


def historique() -> list[s.Execution]:
    """Les exécutions gardées en mémoire, la plus récente d'abord (sans leur journal)."""
    with _verrou:
        ids = list(_executions)
    return [lire(i, avec_journal=False) for i in reversed(ids)]


def fichier_de_sortie(chemin: str) -> Path:
    """Un fichier de out/, en refusant tout chemin qui en sortirait (../, chemin absolu...)."""
    racine = config.DOSSIER_OUT.resolve()
    cible = (racine / chemin).resolve()
    if not cible.is_relative_to(racine) or not cible.is_file():
        raise services.Introuvable(f"Fichier introuvable dans out/ : {chemin}")
    return cible
