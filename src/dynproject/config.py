"""Paramètres centraux du projet : chemins et règles métier.

Tout ce qui peut changer d'un usage à l'autre est ici, et nulle part ailleurs.
Les scripts, l'interface et l'agent IA lisent ces valeurs.
"""
from pathlib import Path

# ---------- Chemins ----------
# src/dynproject/config.py -> parents[2] = racine du projet
RACINE = Path(__file__).resolve().parents[2]
DOSSIER_RAW = RACINE / "data" / "raw"              # bronze : données brutes, jamais modifiées
DOSSIER_PROCESSED = RACINE / "data" / "processed"  # silver : schéma en étoile, regénérable
DOSSIER_OUT = RACINE / "out"                       # gold / restitution : CSV d'analyse, graphiques

FICHIER_HISTORIQUE = DOSSIER_RAW / "historique_parapharmacie_5ans.csv"
FICHIER_TG_COMPACT = DOSSIER_RAW / "tg_compact.txt"

# ---------- Format des CSV (format français) ----------
CSV_SEP = ";"
CSV_DECIMAL = ","

# ---------- Règles métier ----------
SEMAINES_APRES_DIFFUSION = 4   # semaines colorées « après diffusion »
SEMAINES_AVANT_REFERENCE = 4   # semaines avant diffusion servant à recaler la référence
SEMAINES_PAR_AN = 52           # 52 semaines = même jour de la semaine, un an avant
