"""Lecture et écriture des tables, et objet Etoile qui les garde en mémoire.

Le schéma en étoile est stocké de deux façons dans data/processed (écrites par etl.exporter) :
  dynamics.db   base SQLite : la source utilisée par le projet (types conservés, requêtes SQL possibles) ;
  *.csv         les mêmes tables au format français, pour les ouvrir dans un tableur.
"""
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import config

# Colonnes de dates de chaque table : SQLite et CSV les stockent en texte AAAA-MM-JJ
COLONNES_DATES = {
    "fait_ventes_stock": ["semaine"],
    "fait_diffusions": ["date_debut", "date_fin"],
    "fait_commandes": ["semaine_commande", "date_reception_prevue"],
    "fait_receptions": ["semaine_reception"],
    "dim_temps": ["semaine"],
}

# Index uniques créés dans la base : la clé de chaque table (contrôle d'unicité + accès rapide)
INDEX = {
    "dim_produit": ("code_produit", True),
    "dim_fournisseur": ("code_fournisseur", True),
    "dim_temps": ("semaine", True),
    "dim_emplacement": ("id_emplacement", True),
    "fait_ventes_stock": ("code_produit, semaine", True),
    "fait_commandes": ("num_commande", True),
    "fait_receptions": ("num_reception, num_commande", True),
    "fait_diffusions": ("id_diffusion", True),
}


def chemin_base(dossier: Path = config.DOSSIER_PROCESSED) -> Path:
    return Path(dossier) / config.BASE_DONNEES.name


def lire_table(nom: str, dossier: Path = config.DOSSIER_PROCESSED) -> pd.DataFrame:
    """Lit une table du schéma en étoile : dans la base SQLite si elle existe, sinon dans le CSV."""
    base = chemin_base(dossier)
    if base.exists():
        with closing(sqlite3.connect(base)) as con:
            return pd.read_sql_query(f'SELECT * FROM "{nom}"', con)
    chemin = Path(dossier) / f"{nom}.csv"
    if not chemin.exists():
        raise FileNotFoundError(f"{base} et {chemin} introuvables. Lancez d'abord : python scripts/build_star.py")
    return pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)


def requete(sql: str, dossier: Path = config.DOSSIER_PROCESSED, **parametres) -> pd.DataFrame:
    """Exécute une requête SQL sur la base et rend le résultat.

    Exemple : requete("SELECT categorie, COUNT(*) AS n FROM dim_produit GROUP BY categorie")
    Les valeurs variables se passent en paramètres nommés, jamais collées dans le texte SQL :
      requete("SELECT * FROM fait_ventes_stock WHERE code_produit = :code", code="PARA0013")
    """
    base = chemin_base(dossier)
    if not base.exists():
        raise FileNotFoundError(f"{base} introuvable. Lancez d'abord : python scripts/build_star.py")
    with closing(sqlite3.connect(base)) as con:
        return pd.read_sql_query(sql, con, params=parametres or None)


def ecrire_base(tables: dict, chemin: Path = config.BASE_DONNEES) -> Path:
    """Écrit toutes les tables dans une base SQLite neuve (remplace l'ancienne), avec leurs index."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(".tmp")
    temporaire.unlink(missing_ok=True)
    with closing(sqlite3.connect(temporaire)) as con:
        for nom, t in tables.items():
            t = t.copy()
            for c in COLONNES_DATES.get(nom, []):
                t[c] = pd.to_datetime(t[c]).dt.strftime("%Y-%m-%d")
            t.to_sql(nom, con, index=False)
            if nom in INDEX:
                colonnes, unique = INDEX[nom]
                con.execute(f'CREATE {"UNIQUE " if unique else ""}INDEX "ix_{nom}" ON "{nom}" ({colonnes})')
        con.commit()
    temporaire.replace(chemin)          # la base n'est remplacée qu'une fois entièrement écrite
    return chemin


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
    commandes    fait_commandes    : 1 ligne = 1 commande fournisseur (utilisée par rupture.py)
    receptions   fait_receptions   : 1 ligne = 1 commande reçue      (utilisée par rupture.py)
    """
    ventes: pd.DataFrame
    diffusions: pd.DataFrame
    produits: pd.DataFrame
    emplacements: pd.DataFrame
    commandes: pd.DataFrame = None
    receptions: pd.DataFrame = None
    _par_produit: dict = field(default=None, init=False, repr=False)
    _cache: dict = field(default_factory=dict, init=False, repr=False)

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

    def memo(self, cle: tuple, calcul):
        """Mémoïsation : calcule une seule fois un résultat intermédiaire et le garde en mémoire.

        Les pages redemandent souvent la même chose (la série d'un produit diffusé sur deux écrans,
        les diffusions d'un produit pour chaque période...) : on ne refait pas le calcul.
        Les tables de l'Etoile ne doivent pas être modifiées après le chargement.
        """
        if cle not in self._cache:
            self._cache[cle] = calcul()
        return self._cache[cle]

    def diffusions_produit(self, code_produit: str) -> pd.DataFrame:
        """Les lignes de fait_diffusions d'un produit (découpage fait une seule fois)."""
        par_produit = self.memo(("diffusions_par_produit",),
                                lambda: {c: g for c, g in self.diffusions.groupby("code_produit")})
        return par_produit.get(code_produit, self.diffusions.iloc[0:0])

    def produit(self, code_produit: str) -> pd.Series:
        """La ligne de dim_produit d'un produit (libellé, catégorie, prix...)."""
        ligne = self.produits[self.produits["code_produit"] == code_produit]
        if ligne.empty:
            raise KeyError(f"Produit inconnu : {code_produit}")
        return ligne.iloc[0]


def convertir_dates(nom: str, t: pd.DataFrame) -> pd.DataFrame:
    """Convertit en dates les colonnes de dates d'une table (texte AAAA-MM-JJ -> Timestamp)."""
    t = t.copy()
    for c in COLONNES_DATES.get(nom, []):
        t[c] = pd.to_datetime(t[c])
    return t


def etoile_depuis_tables(tables: dict) -> Etoile:
    """Construit l'Etoile à partir d'un dictionnaire de tables (celui d'etl.construire_etoile)."""
    t = {nom: convertir_dates(nom, df) for nom, df in tables.items()}
    return Etoile(ventes=t["fait_ventes_stock"], diffusions=t["fait_diffusions"],
                  produits=t["dim_produit"], emplacements=t["dim_emplacement"],
                  commandes=t.get("fait_commandes"), receptions=t.get("fait_receptions"))


def charger_etoile(dossier: Path = config.DOSSIER_PROCESSED) -> Etoile:
    """Charge les tables utiles et convertit les colonnes de dates."""
    noms = ["fait_ventes_stock", "fait_diffusions", "dim_produit", "dim_emplacement",
            "fait_commandes", "fait_receptions"]
    return etoile_depuis_tables({nom: lire_table(nom, dossier) for nom in noms})
