"""Lecture et écriture des tables, et objet Etoile qui les garde en mémoire."""
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import config


def lire_table(nom: str, dossier: Path = config.DOSSIER_PROCESSED) -> pd.DataFrame:
    """Lit une table du schéma en étoile (CSV au format français)."""
    chemin = Path(dossier) / f"{nom}.csv"
    if not chemin.exists():
        raise FileNotFoundError(f"{chemin} introuvable. Lancez d'abord : python scripts/build_star.py")
    return pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)


def ecrire_csv(df: pd.DataFrame, chemin: Path) -> Path:
    """Écrit un CSV au format français (UTF-8, dates AAAA-MM-JJ)."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL, index=False, date_format="%Y-%m-%d")
    return chemin


@dataclass
class Etoile:
    """Les tables du schéma en étoile utiles aux analyses, dates converties.

    ventes       fait_ventes_stock : 1 ligne = 1 produit x 1 semaine
    diffusions   fait_diffusions   : 1 ligne = 1 diffusion (un produit, un emplacement, n semaines)
    produits     dim_produit       : 1 ligne = 1 produit
    emplacements dim_emplacement   : 1 ligne = 1 TG ou la vitrine
    """
    ventes: pd.DataFrame
    diffusions: pd.DataFrame
    produits: pd.DataFrame
    emplacements: pd.DataFrame
    _par_produit: dict = field(default=None, init=False, repr=False)

    def historique(self, code_produit: str) -> pd.DataFrame:
        """Toutes les semaines d'un produit, indexées par semaine.

        Le découpage par produit est fait une seule fois (groupby) puis gardé en mémoire :
        les pages appellent cette méthode des centaines de fois.
        """
        if self._par_produit is None:
            self._par_produit = {c: g.set_index("semaine").sort_index()
                                 for c, g in self.ventes.groupby("code_produit")}
        if code_produit not in self._par_produit:
            raise KeyError(f"Produit inconnu : {code_produit}")
        return self._par_produit[code_produit]

    def produit(self, code_produit: str) -> pd.Series:
        """La ligne de dim_produit d'un produit (libellé, catégorie, prix...)."""
        ligne = self.produits[self.produits["code_produit"] == code_produit]
        if ligne.empty:
            raise KeyError(f"Produit inconnu : {code_produit}")
        return ligne.iloc[0]


def charger_etoile(dossier: Path = config.DOSSIER_PROCESSED) -> Etoile:
    """Charge les 4 tables utiles et convertit les colonnes de dates."""
    ventes = lire_table("fait_ventes_stock", dossier)
    diffusions = lire_table("fait_diffusions", dossier)
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])
    diffusions["date_fin"] = pd.to_datetime(diffusions["date_fin"])
    return Etoile(ventes=ventes, diffusions=diffusions,
                  produits=lire_table("dim_produit", dossier),
                  emplacements=lire_table("dim_emplacement", dossier))
