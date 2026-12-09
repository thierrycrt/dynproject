"""Paramètres centraux du projet : chemins, format des fichiers, règles métier.

Tout ce qui peut changer d'un usage à l'autre est ici et nulle part ailleurs.
Les autres modules importent ces valeurs (from . import config).
"""
from pathlib import Path

# ---------- Chemins ----------
# Ce fichier est dans src/dynproject/ : parents[2] = racine du projet.
# Les chemins sont calculés à partir de l'emplacement du fichier, pas du dossier où l'on lance
# la commande : les scripts marchent depuis n'importe quel dossier.
RACINE = Path(__file__).resolve().parents[2]
DOSSIER_RAW = RACINE / "data" / "raw"              # bronze : données brutes, jamais modifiées
DOSSIER_PROCESSED = RACINE / "data" / "processed"  # silver : schéma en étoile, regénérable
DOSSIER_OUT = RACINE / "out"                       # restitution : pages HTML
BASE_DONNEES = DOSSIER_PROCESSED / "dynamics.db"   # le schéma en étoile dans une base SQLite

# Suivi des exécutions (suivi.py) : runs et artefacts MLflow dans le dossier mlruns/ à la racine.
# Stockage « fichiers » plutôt que SQLite : MLflow 3.1 ne fonctionne pas en SQLite avec SQLAlchemy >= 2.1.
# La variable d'environnement MLFLOW_TRACKING_URI, si elle est posée, remplace MLFLOW_URI.
DOSSIER_MLFLOW = RACINE / "mlruns"
MLFLOW_URI = DOSSIER_MLFLOW.as_uri()

# Données brutes : 3 pharmacies, 15 fichiers sources (générés par simulation/generer_3PH_historique5ans.py)
DOSSIER_SOURCES = DOSSIER_RAW / "3PH_historique5ans"
# Les anciennes données v2 (une seule pharmacie) sont archivées dans data/raw/v1.5 : elles ne servent
# plus qu'à simulation/generer_3PH_historique5ans.py (catalogue, saisonnalité, niveaux de demande).
DOSSIER_RAW_V2 = DOSSIER_RAW / "v1.5"

# ---------- Pharmacies ----------
# Chaque analyse porte sur UNE pharmacie (option --pharmacie des scripts). PH03 est la pharmacie test
# (chiffres réguliers, sert à contrôler les scripts) : à exclure des présentations.
PHARMACIES = ("PH01", "PH02", "PH03")
PHARMACIE_DEFAUT = "PH01"

# ---------- Format des CSV (format français) ----------
CSV_SEP = ";"
CSV_DECIMAL = ","

# ---------- Règles métier ----------
SEMAINES_PAR_AN = 52              # 52 semaines = même jour de la semaine, un an avant
SEMAINES_AVANT_REFERENCE = 4      # semaines avant une diffusion qui servent à recaler la référence
SEMAINES_APRES_DIFFUSION = 4      # semaines colorées « après diffusion » dans la fiche produit

# Hypothèse : aucun coût d'écran dans les données. Coût d'une semaine de diffusion d'UN produit
# sur UN emplacement, en euros. Sert uniquement à la rentabilité = CA additionnel / coût.
COUT_SEMAINE_DIFFUSION = 100.0

# ---------- Risque de rupture (rupture.py) ----------
HORIZONS_RUPTURE = (15, 30, 60)   # jours
SEUIL_RUPTURE_PROBABLE = 0.50     # proba >= 50 % -> « probable »
SEUIL_RUPTURE_SURVEILLER = 0.20   # proba >= 20 % -> « à surveiller »
# Bornes de l'option --simulations : au-delà, les tableaux de la simulation (simulations x jours)
# ne tiennent plus en mémoire et le script ferait tomber la machine.
SIMULATIONS_MIN = 100
SIMULATIONS_MAX = 20_000
