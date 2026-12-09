"""Permet de lancer pytest sans avoir installé le paquet (pip install -e .)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# Les tests (et les scripts qu'ils lancent) n'écrivent pas dans le suivi MLflow du projet.
os.environ["DYNPROJECT_MLFLOW"] = "0"
