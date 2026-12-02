"""Lecture et écriture des tables du schéma en étoile."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from . import config


def lire_table(nom: str, dossier: Path = config.DOSSIER_PROCESSED) -> pd.DataFrame:
    """Lit une table du schéma en étoile (CSV au format français)."""
    chemin = Path(dossier) / f"{nom}.csv"
    if not chemin.exists():
        raise FileNotFoundError(
            f"{chemin} introuvable. Lancez d'abord : py scripts/build_star.py")
    return pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)


def ecrire_csv(df: pd.DataFrame, chemin: Path, index: bool = False, excel: bool = True) -> Path:
    """Écrit un CSV au format français.

    excel=True ajoute un BOM UTF-8 pour qu'Excel affiche bien les accents (fichiers d'analyse).
    excel=False écrit de l'UTF-8 simple (tables du schéma, lues par du code).
    """
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL, index=index,
              encoding="utf-8-sig" if excel else "utf-8", date_format="%Y-%m-%d")
    return chemin


@dataclass
class Etoile:
    """Les tables du schéma en étoile dont les analyses ont besoin, avec les dates converties."""
    ventes: pd.DataFrame      # fait_ventes_stock : 1 ligne = produit x semaine
    diffusions: pd.DataFrame  # fait_diffusions   : 1 ligne = 1 diffusion
    produits: pd.DataFrame    # dim_produit       : 1 ligne = 1 produit
    emplacements: pd.DataFrame | None = None  # dim_emplacement : 1 ligne = 1 TG ou la vitrine

    def libelle(self, code_produit: str) -> str:
        """Libellé d'un produit à partir de son code (erreur claire si inconnu)."""
        ligne = self.produits.loc[self.produits["code_produit"] == code_produit, "libelle"]
        if ligne.empty:
            raise KeyError(f"Produit inconnu : {code_produit}")
        return ligne.iat[0]


def charger_etoile(dossier: Path = config.DOSSIER_PROCESSED) -> Etoile:
    """Charge les tables utiles aux analyses et convertit les colonnes de dates."""
    ventes = lire_table("fait_ventes_stock", dossier)
    diffusions = lire_table("fait_diffusions", dossier)
    produits = lire_table("dim_produit", dossier)
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])
    diffusions["date_fin"] = pd.to_datetime(diffusions["date_fin"])
    return Etoile(ventes=ventes, diffusions=diffusions, produits=produits,
                  emplacements=lire_table("dim_emplacement", dossier))
