"""Lecture et écriture des tables, et objet Etoile : la vue d'UNE pharmacie gardée en mémoire.

Le schéma en étoile (3 pharmacies) est stocké de deux façons dans data/processed (écrites par etl.exporter) :
  dynamics.db   base SQLite : la source utilisée par le projet (types conservés, requêtes SQL possibles) ;
  *.csv         les mêmes tables au format français, pour les ouvrir dans un tableur.

Les analyses (produit, emplacement, parc, rupture, prévision) travaillent toujours sur une seule pharmacie :
charger_etoile("PH02") lit les lignes de PH02 et les présente avec les colonnes habituelles
(fait_ventes_stock, dim_produit avec le prix de la pharmacie, ses têtes de gondole, ses commandes...).
"""
import argparse
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import config

# Colonnes de dates de chaque table : SQLite et CSV les stockent en texte AAAA-MM-JJ (date_heure : + hh:mm:ss)
COLONNES_DATES = {
    "dim_temps": ["semaine"],
    "dim_date": ["date", "semaine"],
    "dim_tarif": ["date_debut", "date_fin"],
    "fait_tickets": ["date_heure", "date", "semaine"],
    "fait_lignes_vente": ["date", "semaine"],
    "fait_manquants": ["date", "semaine"],
    "fait_commandes": ["date_commande", "semaine_commande", "date_livraison_prevue"],
    "fait_receptions": ["date_reception", "semaine_reception", "date_peremption"],
    "fait_diffusions": ["date_debut", "date_fin"],
    "fait_ventes_stock": ["semaine"],
}

# Clé de chaque table : index UNIQUE créé dans la base (contrôle d'unicité + accès rapide)
INDEX = {
    "dim_pharmacie": "code_pharmacie",
    "dim_produit": "code_produit",
    "dim_fournisseur": "code_fournisseur",
    "dim_temps": "semaine",
    "dim_date": "date",
    "dim_emplacement": "code_pharmacie, id_emplacement",
    "dim_tarif": "code_pharmacie, code_produit, date_debut",
    "dim_assortiment": "code_pharmacie, code_produit",
    "fait_tickets": "id_vente",
    "fait_lignes_vente": "id_ligne_vente",
    "fait_manquants": "code_pharmacie, code_produit, date",
    "fait_commandes": "id_ligne_commande",
    "fait_receptions": "id_ligne_reception",
    "fait_diffusions": "id_diffusion",
    "fait_ventes_stock": "code_pharmacie, code_produit, semaine",
}
# Index non uniques : les accès fréquents
INDEX_SECONDAIRES = {
    "fait_lignes_vente": ["code_pharmacie, code_produit, semaine", "id_vente"],
    "fait_tickets": ["code_pharmacie, date"],
}

# Les tables dont a besoin une Etoile (une pharmacie)
TABLES_ETOILE = ["dim_pharmacie", "dim_produit", "dim_assortiment", "dim_tarif", "dim_emplacement",
                 "fait_ventes_stock", "fait_diffusions", "fait_commandes", "fait_receptions"]


def chemin_base(dossier: Path = config.DOSSIER_PROCESSED) -> Path:
    return Path(dossier) / config.BASE_DONNEES.name


def lire_table(nom: str, dossier: Path = config.DOSSIER_PROCESSED, pharmacie: str | None = None) -> pd.DataFrame:
    """Lit une table du schéma en étoile (base SQLite, sinon CSV).

    pharmacie="PH01" : seulement les lignes de cette pharmacie (si la table a une colonne code_pharmacie).
    """
    base = chemin_base(dossier)
    if base.exists():
        with closing(sqlite3.connect(base)) as con:
            colonnes = [c[1] for c in con.execute(f'PRAGMA table_info("{nom}")')]
            if not colonnes:
                raise KeyError(f"Table absente de {base} : {nom}. Relancez : python scripts/build_star.py")
            if pharmacie and "code_pharmacie" in colonnes:
                return pd.read_sql_query(f'SELECT * FROM "{nom}" WHERE code_pharmacie = ?', con, params=(pharmacie,))
            return pd.read_sql_query(f'SELECT * FROM "{nom}"', con)
    chemin = Path(dossier) / f"{nom}.csv"
    if not chemin.exists():
        raise FileNotFoundError(f"{base} et {chemin} introuvables. Lancez d'abord : python scripts/build_star.py")
    t = pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)
    return t[t["code_pharmacie"] == pharmacie] if pharmacie and "code_pharmacie" in t else t


def requete(sql: str, dossier: Path = config.DOSSIER_PROCESSED, **parametres) -> pd.DataFrame:
    """Exécute une requête SQL sur la base et rend le résultat.

    Exemple : requete("SELECT categorie, COUNT(*) AS n FROM dim_produit GROUP BY categorie")
    Les valeurs variables se passent en paramètres nommés, jamais collées dans le texte SQL :
      requete("SELECT * FROM fait_ventes_stock WHERE code_pharmacie = :ph AND code_produit = :code",
              ph="PH01", code="PARA0013")
    """
    base = chemin_base(dossier)
    if not base.exists():
        raise FileNotFoundError(f"{base} introuvable. Lancez d'abord : python scripts/build_star.py")
    with closing(sqlite3.connect(base)) as con:
        return pd.read_sql_query(sql, con, params=parametres or None)


def _en_texte(t: pd.DataFrame) -> pd.DataFrame:
    """Dates -> texte AAAA-MM-JJ (date_heure : AAAA-MM-JJ hh:mm:ss), comme dans les CSV."""
    t = t.copy()
    for c in t.columns:
        if pd.api.types.is_datetime64_any_dtype(t[c]):
            t[c] = t[c].dt.strftime("%Y-%m-%d %H:%M:%S" if c == "date_heure" else "%Y-%m-%d")
    return t


def ecrire_base(tables: dict, chemin: Path = config.BASE_DONNEES) -> Path:
    """Écrit toutes les tables dans une base SQLite neuve (remplace l'ancienne), avec leurs index."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(".tmp")
    temporaire.unlink(missing_ok=True)
    with closing(sqlite3.connect(temporaire)) as con:
        for nom, t in tables.items():
            _en_texte(t).to_sql(nom, con, index=False)
            if nom in INDEX:
                con.execute(f'CREATE UNIQUE INDEX "ix_{nom}" ON "{nom}" ({INDEX[nom]})')
            for k, colonnes in enumerate(INDEX_SECONDAIRES.get(nom, [])):
                con.execute(f'CREATE INDEX "ix_{nom}_{k}" ON "{nom}" ({colonnes})')
        con.commit()
    temporaire.replace(chemin)          # la base n'est remplacée qu'une fois entièrement écrite
    return chemin


def ecrire_csv(df: pd.DataFrame, chemin: Path) -> Path:
    """Écrit un CSV au format français (UTF-8, dates AAAA-MM-JJ)."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    _en_texte(df).to_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL, index=False)
    return chemin


def _nom_de_fichier(texte: str) -> str:
    """« Pharmacie du Centre » -> « Pharmacie_du_Centre » ; tout caractère hors lettres, chiffres, - et _ devient _."""
    return re.sub(r"[^\w-]+", "_", texte).strip("_") or "sans_nom"


@dataclass
class Etoile:
    """Les tables d'UNE pharmacie utiles aux analyses, dates converties.

    ventes       fait_ventes_stock : 1 ligne = 1 produit x 1 semaine (produits de l'assortiment)
    diffusions   fait_diffusions   : 1 ligne = 1 diffusion (un produit, une tête de gondole, n semaines)
    produits     dim_produit       : 1 ligne = 1 produit de l'assortiment, avec le prix actuel de la pharmacie
    emplacements dim_emplacement   : 1 ligne = 1 tête de gondole de la pharmacie
    commandes    fait_commandes    : 1 ligne = 1 produit commandé (num_commande = n° de ligne de commande)
    receptions   fait_receptions   : 1 ligne = 1 ligne de commande reçue
    pharmacie / nom_pharmacie : « PH01 » / « Pharmacie du Centre »
    """
    ventes: pd.DataFrame
    diffusions: pd.DataFrame
    produits: pd.DataFrame
    emplacements: pd.DataFrame
    commandes: pd.DataFrame = None
    receptions: pd.DataFrame = None
    pharmacie: str = ""
    nom_pharmacie: str = ""
    _par_produit: dict = field(default=None, init=False, repr=False)
    _cache: dict = field(default_factory=dict, init=False, repr=False)

    @property
    def libelle(self) -> str:
        """« PH01 · Pharmacie du Centre » : affiché dans les pages."""
        return f"{self.pharmacie} · {self.nom_pharmacie}" if self.pharmacie else ""

    @property
    def suffixe(self) -> str:
        """« PH01_Pharmacie_du_Centre » : ajouté au nom de chaque fichier produit pour la pharmacie."""
        # Seuls lettres, chiffres, - et _ sont gardés : un nom contenant / ou .. ne peut pas faire écrire ailleurs
        return f"{self.pharmacie}_{_nom_de_fichier(self.nom_pharmacie)}" if self.pharmacie else "sans_pharmacie"

    def historique(self, code_produit: str) -> pd.DataFrame:
        """Toutes les semaines d'un produit, indexées par semaine.

        Le découpage par produit est fait une seule fois (groupby) puis gardé en mémoire :
        les pages appellent cette méthode des centaines de fois.
        """
        if self._par_produit is None:
            self._par_produit = {c: g.set_index("semaine").sort_index()
                                 for c, g in self.ventes.groupby("code_produit")}
        if code_produit not in self._par_produit:
            raise KeyError(f"Produit inconnu dans {self.libelle or 'la pharmacie'} : {code_produit}")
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
            raise KeyError(f"Produit inconnu dans {self.libelle or 'la pharmacie'} : {code_produit}")
        return ligne.iloc[0]

    def produit_le_plus_diffuse(self) -> str:
        """Le produit qui a eu le plus de diffusions (fiche produit par défaut)."""
        if self.diffusions.empty:
            return self.produits["code_produit"].iloc[0]
        return self.diffusions["code_produit"].value_counts().sort_index().idxmax()


def convertir_dates(nom: str, t: pd.DataFrame) -> pd.DataFrame:
    """Convertit en dates les colonnes de dates d'une table (texte AAAA-MM-JJ -> Timestamp)."""
    t = t.copy()
    for c in COLONNES_DATES.get(nom, []):
        if c in t:
            t[c] = pd.to_datetime(t[c])
    return t


def etoile_depuis_tables(tables: dict, pharmacie: str = config.PHARMACIE_DEFAUT) -> Etoile:
    """Construit la vue d'une pharmacie à partir des tables du schéma (toutes pharmacies ou déjà filtrées).

    Les analyses ont été écrites pour un seul magasin : on leur donne les mêmes colonnes qu'avant.
      - ventes   : promo = 0 (les données 3 pharmacies n'ont pas de promotion, seulement des TG) ;
      - produits : l'assortiment de la pharmacie, prix_vente_ttc / prix_achat_ht = son dernier tarif ;
      - commandes / receptions : une « commande » = une ligne de commande (un produit), reliée à sa réception.
    """
    if pharmacie not in config.PHARMACIES:
        raise KeyError(f"Pharmacie inconnue : {pharmacie} (connues : {', '.join(config.PHARMACIES)})")
    t = {nom: convertir_dates(nom, df) for nom, df in tables.items()}

    def de(nom):
        df = t[nom]
        return df[df["code_pharmacie"] == pharmacie].drop(columns="code_pharmacie").reset_index(drop=True)

    ph = t["dim_pharmacie"].set_index("code_pharmacie").loc[pharmacie]
    tarif = (de("dim_tarif").sort_values("date_debut").groupby("code_produit").last()
             [["prix_achat_ht", "prix_vente_ttc"]])
    produits = (t["dim_produit"][t["dim_produit"]["code_produit"].isin(de("dim_assortiment")["code_produit"])]
                .merge(tarif, left_on="code_produit", right_index=True, how="left")
                .sort_values("code_produit").reset_index(drop=True))

    ventes = de("fait_ventes_stock")
    ventes["promo"] = 0

    diffusions = de("fait_diffusions")
    diffusions["ecran"] = "Pulse"
    diffusions["source"] = "diffusions_tg"

    c = de("fait_commandes")
    commandes = pd.DataFrame({
        "num_commande": c["id_ligne_commande"].astype(str), "num_commande_fournisseur": c["num_commande"],
        "semaine_commande": c["semaine_commande"], "code_produit": c["code_produit"],
        "qte_commandee": c["quantite_commandee"], "date_reception_prevue": c["date_livraison_prevue"]})
    r = de("fait_receptions")
    receptions = pd.DataFrame({
        "num_reception": r["num_reception"], "num_commande": r["id_ligne_commande"].astype(str),
        "semaine_reception": r["semaine_reception"], "code_produit": r["code_produit"],
        "qte_recue": r["quantite_recue"], "retard_sem": r["retard_sem"]})

    return Etoile(ventes=ventes, diffusions=diffusions, produits=produits, emplacements=de("dim_emplacement"),
                  commandes=commandes, receptions=receptions, pharmacie=pharmacie, nom_pharmacie=ph["nom"])


def charger_etoile(pharmacie: str = config.PHARMACIE_DEFAUT, dossier: Path = config.DOSSIER_PROCESSED) -> Etoile:
    """Charge la vue d'une pharmacie depuis la base (seules ses lignes sont lues)."""
    if pharmacie not in config.PHARMACIES:
        raise KeyError(f"Pharmacie inconnue : {pharmacie} (connues : {', '.join(config.PHARMACIES)})")
    return etoile_depuis_tables({nom: lire_table(nom, dossier, pharmacie) for nom in TABLES_ETOILE}, pharmacie)


def ajouter_option_pharmacie(parser, plusieurs: bool = False) -> None:
    """Ajoute l'option --pharmacie à un script (une seule, ou plusieurs avec plusieurs=True)."""
    if plusieurs:
        parser.add_argument("--pharmacie", nargs="+", choices=config.PHARMACIES, default=list(config.PHARMACIES),
                            help="pharmacie(s) à traiter (défaut : toutes)")
    else:
        parser.add_argument("--pharmacie", choices=config.PHARMACIES, default=config.PHARMACIE_DEFAUT,
                            help=f"pharmacie analysée (défaut : {config.PHARMACIE_DEFAUT})")


def nombre_simulations(texte: str) -> int:
    """Type argparse de l'option --simulations : un entier entre SIMULATIONS_MIN et SIMULATIONS_MAX."""
    try:
        n = int(texte)
    except ValueError as err:
        raise argparse.ArgumentTypeError(f"entier attendu : {texte}") from err
    if not config.SIMULATIONS_MIN <= n <= config.SIMULATIONS_MAX:
        raise argparse.ArgumentTypeError(
            f"entre {config.SIMULATIONS_MIN} et {config.SIMULATIONS_MAX} simulations (demandé : {n})")
    return n
