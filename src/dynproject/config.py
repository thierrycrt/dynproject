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

# Données brutes de la version 2 (générées par simulation/generer_donnees_v2.py)
FICHIER_HISTORIQUE = DOSSIER_RAW / "historique_parapharmacie_5ans_v2.csv"
FICHIER_TG_COMPACT = DOSSIER_RAW / "tg_compact_v2.txt"
FICHIER_TETES_DE_GONDOLE = DOSSIER_RAW / "tetes_de_gondole.csv"     # quelles TG existent
FICHIER_DIFFUSIONS_VITRINE = DOSSIER_RAW / "diffusions_vitrine.csv"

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
