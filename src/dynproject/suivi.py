"""Suivi des exécutions avec MLflow : paramètres, mesures et fichiers produits par chaque script.

Chaque script ouvre une « exécution » (un run MLflow) dans l'expérience dynproject/<nom du script> :

    with suivi.execution("risque_rupture", pharmacie=args.pharmacie, simulations=args.simulations) as s:
        ...
        s.mesures({"nb_produits": len(res)})
        s.fichier(chemin_csv)

Ce qui est enregistré automatiquement : la commande lancée, la pharmacie, la durée, le statut (réussi / échec)
et, quand le script est lancé par scripts/tout.py, l'identifiant du lot (tag « lot ») qui relie les exécutions
d'une même regénération.

Où : le dossier mlruns/ à la racine du projet, quel que soit le dossier d'où l'on lance le script
(config.MLFLOW_URI). La variable MLFLOW_TRACKING_URI permet d'envoyer les runs ailleurs (serveur MLflow...).
Voir les runs (depuis la racine du projet) :
    mlflow ui            puis ouvrir http://127.0.0.1:5000

Désactiver : DYNPROJECT_MLFLOW=0 (les tests le font). Si MLflow n'est pas installé, ou si un enregistrement
échoue, le script continue normalement : le suivi ne fait jamais tomber un calcul.
"""
import atexit
import math
import numbers
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import config

VARIABLE_ACTIVATION = "DYNPROJECT_MLFLOW"
VARIABLE_LOT = "DYNPROJECT_LOT"          # posée par scripts/tout.py pour les scripts qu'il lance
_CARACTERES_REFUSES = re.compile(r"[^\w\-. /:]")   # MLflow n'accepte que lettres, chiffres, _ - . espace / :
_mlflow = None


def actif() -> bool:
    """Vrai si le suivi est demandé (DYNPROJECT_MLFLOW différent de 0) et si MLflow est installé."""
    global _mlflow
    if os.environ.get(VARIABLE_ACTIVATION, "1").strip().lower() in ("0", "non", "false", "no", "off"):
        return False
    if _mlflow is None:
        try:
            import mlflow  # import tardif : MLflow met 1 à 2 s à se charger
        except ModuleNotFoundError:
            return False
        _mlflow = mlflow
    return True


def nom_valide(texte) -> str:
    """Un nom de paramètre ou de mesure accepté par MLflow (« WAPE_% » -> « WAPE_pct »)."""
    texte = str(texte).replace("%", "pct")
    texte = re.sub(r"[ _]*_[ _]*", "_", _CARACTERES_REFUSES.sub("_", texte))
    return re.sub(r"_*/_*", "/", texte).strip("_ ") or "sans_nom"


def _avertir(action: str, erreur: Exception) -> None:
    print(f"[MLflow] {action} impossible ({type(erreur).__name__}: {erreur}) — le script continue.", file=sys.stderr)


class Suivi:
    """Une exécution suivie. Sans MLflow (ou désactivé), toutes les méthodes ne font rien."""

    def __init__(self, run=None):
        self.run = run
        self._debut = time.perf_counter()
        self._termine = run is None

    @property
    def actif(self) -> bool:
        return self.run is not None and not self._termine

    @property
    def id(self) -> str | None:
        return self.run.info.run_id if self.run is not None else None

    def _faire(self, action: str, fonction, *args, **kwargs):
        """Appelle fonction (une fonction, ou le nom d'une fonction de mlflow) si le suivi est actif."""
        if not self.actif:
            return None
        try:
            if isinstance(fonction, str):
                fonction = getattr(_mlflow, fonction)
            return fonction(*args, **kwargs)
        except Exception as e:  # le suivi ne doit jamais interrompre un calcul
            _avertir(action, e)
            return None

    # ---------- ce qu'on enregistre ----------
    def parametres(self, valeurs: dict | None = None, **autres) -> None:
        """Les réglages de l'exécution (options du script, hyperparamètres...). Les valeurs None sont ignorées."""
        p = {nom_valide(k): str(v)[:5000] for k, v in {**(valeurs or {}), **autres}.items() if v is not None}
        self._faire("enregistrement des paramètres", "log_params", p)

    def tags(self, valeurs: dict | None = None, **autres) -> None:
        t = {nom_valide(k): str(v)[:5000] for k, v in {**(valeurs or {}), **autres}.items() if v is not None}
        self._faire("enregistrement des tags", "set_tags", t)

    def mesures(self, valeurs: dict, prefixe: str = "", etape: int | None = None) -> None:
        """Les résultats chiffrés. Seules les valeurs numériques sont gardées (textes, None et dates ignorés).

        prefixe : regroupe des mesures dans l'interface (ex. « PARA0019/ », « 12_mois/ »).
        etape   : pour une suite de valeurs (une courbe), le numéro du point.
        """
        m = {}
        for k, v in valeurs.items():
            if isinstance(v, bool):
                v = int(v)
            if isinstance(v, numbers.Real) and not math.isnan(float(v)):
                m[nom_valide(f"{prefixe}{k}")] = float(v)
        if m:
            self._faire("enregistrement des mesures", "log_metrics", m, step=etape)

    def fichier(self, chemin, dossier: str | None = None) -> None:
        """Copie un fichier produit (page HTML, CSV...) dans les artefacts de l'exécution."""
        chemin = Path(chemin)
        if chemin.is_file():
            self._faire(f"copie de {chemin.name}", "log_artifact", str(chemin), dossier)

    def texte(self, contenu: str, nom: str) -> None:
        """Enregistre un texte (tableau, rapport...) comme artefact, sans passer par un fichier."""
        self._faire(f"écriture de {nom}", "log_text", contenu, nom)

    def dictionnaire(self, contenu: dict, nom: str) -> None:
        self._faire(f"écriture de {nom}", "log_dict", contenu, nom)

    def modele_sklearn(self, modele, nom: str = "modele", exemple=None) -> None:
        """Enregistre un modèle scikit-learn entraîné (rechargeable avec mlflow.sklearn.load_model)."""
        def _log():
            import mlflow.sklearn
            from mlflow.models import infer_signature
            signature = infer_signature(exemple, modele.predict(exemple)) if exemple is not None else None
            mlflow.sklearn.log_model(modele, name=nom, signature=signature, input_example=exemple)
        self._faire("enregistrement du modèle", _log)

    # ---------- fin ----------
    def terminer(self, statut: str = "FINISHED") -> None:
        """Clôt l'exécution (FINISHED, FAILED ou KILLED) et enregistre sa durée."""
        if not self.actif:
            return
        self.mesures({"duree_s": round(time.perf_counter() - self._debut, 2)})
        self._faire("clôture de l'exécution", "end_run", statut)
        self._termine = True


def demarrer(script: str, pharmacie: str | None = None, experience: str | None = None, **parametres) -> Suivi:
    """Ouvre une exécution et la rend. Préférer « with execution(...) », qui la ferme même en cas d'erreur.

    Pour un script sans fonction main (code au niveau du module), appeler s.terminer() à la fin : si le script
    s'arrête sur une erreur avant, l'exécution est close en FAILED à la sortie de Python.
    """
    if not actif():
        return Suivi()
    try:
        uri = os.environ.get("MLFLOW_TRACKING_URI") or config.MLFLOW_URI
        _mlflow.set_tracking_uri(uri)
        _mlflow.set_experiment(experience or f"dynproject/{script}")   # créée au premier lancement
        if _mlflow.active_run() is not None:      # une exécution restée ouverte (ex. notebook)
            _mlflow.end_run()
        run = _mlflow.start_run(run_name=f"{script} {pharmacie}" if pharmacie else script)
    except Exception as e:
        _avertir("démarrage du suivi", e)
        return Suivi()
    s = Suivi(run)
    s.tags(script=script, pharmacie=pharmacie, lot=os.environ.get(VARIABLE_LOT),
           commande=" ".join([Path(sys.argv[0]).name, *sys.argv[1:]]))
    s.parametres(pharmacie=pharmacie, **parametres)
    atexit.register(s.terminer, "FAILED")          # sans effet si l'exécution a déjà été terminée
    return s


@contextmanager
def execution(script: str, pharmacie: str | None = None, experience: str | None = None, **parametres):
    """Exécution suivie, fermée à la sortie du bloc : FINISHED, FAILED (erreur, SystemExit non nul) ou KILLED."""
    s = demarrer(script, pharmacie, experience, **parametres)
    statut = "FAILED"
    try:
        yield s
        statut = "FINISHED"
    except SystemExit as e:
        statut = "FINISHED" if e.code in (None, 0) else "FAILED"
        raise
    except KeyboardInterrupt:
        statut = "KILLED"
        raise
    finally:
        s.terminer(statut)
