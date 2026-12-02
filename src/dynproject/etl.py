"""Construction du schéma en étoile à partir des données brutes (bronze -> silver).

Entrées (jamais modifiées) :
  historique_parapharmacie_5ans.csv  1 ligne = produit x semaine, tout dans une seule table
  tg_compact.txt                     749 diffusions en tête de gondole (date:codes, * = 2 semaines)
  + les 2 diffusions vitrine de diffusion.csv, reprises dans DIFFUSIONS_VITRINE

Sorties : 4 dimensions + 4 tables de faits.
Usage : tables, controles = construire_etoile(); exporter(tables, dossier)
"""
from pathlib import Path

import pandas as pd

from . import config
from .chargement import ecrire_csv

# Les 2 diffusions vitrine de diffusion.csv (trop peu de lignes pour un fichier à part)
DIFFUSIONS_VITRINE = pd.DataFrame({
    "id_diffusion": ["DIF0001", "DIF0002"],
    "code_produit": ["PARA0013", "PARA0013"],
    "id_emplacement": ["VIT01", "VIT01"],
    "date_debut": ["2026-06-15", "2026-08-10"],
    "nb_semaines": [1, 2],
    "campagne": ["Été 2026 - vague 1", "Été 2026 - vague 2"],
    "source_fichier": ["diffusion.csv", "diffusion.csv"],
})


# ---------- Lecture ----------
def lire_historique(chemin: Path = config.FICHIER_HISTORIQUE) -> pd.DataFrame:
    h = pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)
    h["semaine"] = pd.to_datetime(h["semaine"])
    return h


def lire_tg_compact(chemin: Path = config.FICHIER_TG_COMPACT) -> pd.DataFrame:
    """Reconstruit les diffusions TG depuis la transcription compacte : 2022-01-17:38*,45 ..."""
    lignes = []
    for ligne in Path(chemin).read_text().split():
        date, codes = ligne.split(":")
        for c in codes.split(","):
            lignes.append({"date_debut": date,
                           "code_produit": f"PARA{int(c.rstrip('*')):04d}",
                           "nb_semaines": 2 if c.endswith("*") else 1})
    tg = pd.DataFrame(lignes)
    tg["id_diffusion"] = [f"DIF{i:04d}" for i in range(1, len(tg) + 1)]
    return tg


# ---------- Dimensions ----------
def construire_dim_produit(h: pd.DataFrame) -> pd.DataFrame:
    dim = (h[["code_produit", "libelle", "categorie", "marque", "fournisseur",
              "delai_standard_sem", "conditionnement", "prix_achat_ht", "prix_vente_ttc"]]
           .drop_duplicates()
           .rename(columns={"fournisseur": "code_fournisseur"})
           .sort_values("code_produit")
           .reset_index(drop=True))
    assert dim["code_produit"].is_unique, "un produit a plusieurs versions d'attributs"
    return dim


def construire_dim_fournisseur(dim_produit: pd.DataFrame) -> pd.DataFrame:
    return (dim_produit.groupby("code_fournisseur")
            .agg(nb_produits=("code_produit", "count"),
                 delai_min_sem=("delai_standard_sem", "min"),
                 delai_max_sem=("delai_standard_sem", "max"))
            .reset_index())


def construire_dim_temps(h: pd.DataFrame) -> pd.DataFrame:
    sem = pd.Series(sorted(h["semaine"].unique()))
    iso = sem.dt.isocalendar()
    return pd.DataFrame({
        "semaine": sem.dt.date,
        "annee": sem.dt.year,
        "num_semaine": iso["week"].astype(int).values,
        "mois": sem.dt.month,
        "trimestre": sem.dt.quarter,
        "annee_iso": iso["year"].astype(int).values,
    })


def construire_dim_emplacement(dim_produit: pd.DataFrame) -> pd.DataFrame:
    cats = sorted(dim_produit["categorie"].unique())
    return pd.DataFrame(
        [{"id_emplacement": f"TG{i:02d}", "type_emplacement": "Tête de gondole",
          "libelle": f"TG {c}", "categorie": c} for i, c in enumerate(cats, 1)]
        + [{"id_emplacement": "VIT01", "type_emplacement": "Vitrine",
            "libelle": "Vitrine", "categorie": None}])


# ---------- Faits ----------
def construire_fait_ventes_stock(h: pd.DataFrame) -> pd.DataFrame:
    return h[["semaine", "code_produit", "promo", "stock_debut", "demande", "qte_vendue",
              "ventes_perdues", "stock_fin", "en_cours_fournisseur", "rupture",
              "ca_ttc", "valeur_stock_ht"]].copy()


def construire_fait_commandes(h: pd.DataFrame) -> pd.DataFrame:
    return (h.loc[h["num_commande"].notna(),
                  ["num_commande", "semaine", "code_produit", "qte_commandee", "date_reception_prevue"]]
            .rename(columns={"semaine": "semaine_commande"}))


def construire_fait_receptions(h: pd.DataFrame, fait_commandes: pd.DataFrame):
    """1 ligne par réception.

    242 cellules contiennent 2 réceptions « REC1;REC2 » (violation de la 1re forme normale) :
    on les éclate. Chaque réception livre la quantité exacte de sa commande.
    Retourne (table, contrôle « qte_recue = somme des commandes livrées »).
    """
    r = h.loc[h["num_reception"].notna(),
              ["num_reception", "commandes_receptionnees", "semaine", "code_produit", "qte_recue"]].copy()
    r["num_reception"] = r["num_reception"].str.split(";")
    r["num_commande"] = r["commandes_receptionnees"].str.split(";")
    qte_cmd = fait_commandes.set_index("num_commande")["qte_commandee"]
    controle = bool((r["num_commande"].apply(lambda l: qte_cmd.reindex(l).sum()) == r["qte_recue"]).all())
    rec = (r.explode(["num_reception", "num_commande"])
           .rename(columns={"semaine": "semaine_reception"})
           [["num_reception", "num_commande", "semaine_reception", "code_produit"]]
           .reset_index(drop=True))
    rec["qte_recue"] = qte_cmd.reindex(rec["num_commande"]).values
    return rec, controle


def construire_fait_diffusions(tg: pd.DataFrame, dim_produit: pd.DataFrame,
                               dim_emplacement: pd.DataFrame) -> pd.DataFrame:
    """Diffusions TG (emplacement = TG de la catégorie du produit) + diffusions vitrine."""
    tg = tg.merge(dim_produit[["code_produit", "categorie"]], on="code_produit", how="left")
    tg = tg.merge(dim_emplacement[["id_emplacement", "categorie"]], on="categorie", how="left")
    dd = pd.to_datetime(tg["date_debut"])
    tg["campagne"] = (tg["categorie"] + " - " + dd.dt.year.astype(str) + "-S"
                      + dd.dt.isocalendar()["week"].astype(int).map("{:02d}".format).values)
    tg["source_fichier"] = "diffusion_toutes_TG.csv"

    fd = pd.concat([tg, DIFFUSIONS_VITRINE], ignore_index=True)
    fd["id_diffusion_source"] = fd["id_diffusion"]
    fd["id_diffusion"] = [f"D{i:04d}" for i in range(1, len(fd) + 1)]
    fd["date_fin"] = (pd.to_datetime(fd["date_debut"])
                      + pd.to_timedelta(fd["nb_semaines"] * 7 - 1, unit="D")).dt.date
    fd["ecran"] = "Pulse"
    fd["nb_passages_jour"] = 48
    fd["duree_spot_s"] = 15
    return fd[["id_diffusion", "id_diffusion_source", "source_fichier", "code_produit", "id_emplacement",
               "date_debut", "date_fin", "nb_semaines", "campagne", "ecran", "nb_passages_jour",
               "duree_spot_s"]]


# ---------- Contrôles d'intégrité ----------
def controler(t: dict, tg: pd.DataFrame) -> dict:
    """Contrôles d'intégrité du schéma : {libellé: True/False}."""
    c = {}
    c["Réceptions : 1 ligne = 1 réception (clé unique)"] = t["fait_receptions"]["num_reception"].is_unique
    tg = tg.merge(t["dim_produit"][["code_produit", "categorie"]], on="code_produit", how="left") \
           .merge(t["dim_emplacement"][["id_emplacement", "categorie"]], on="categorie", how="left")
    c["TG : 749 diffusions"] = len(tg) == 749
    c["TG : catégorie trouvée pour chaque produit"] = tg["id_emplacement"].notna().all()

    # Valeurs témoins relevées dans le fichier d'origine diffusion_toutes_TG.csv
    idx = {r: i for i, r in enumerate(tg["id_diffusion"])}
    n_meme_tg = tg.groupby(["id_emplacement", "date_debut"])["code_produit"].transform("count")
    attendu = {"DIF0014": 2, "DIF0024": 2, "DIF0075": 5, "DIF0180": 3, "DIF0332": 3, "DIF0453": 3, "DIF0001": 1}
    c["TG : nb_produits_meme_tg recalculé = valeurs d'origine (échantillon)"] = all(
        n_meme_tg.iloc[idx[k]] == v for k, v in attendu.items())
    temoins = {"DIF0098": ("PARA0068", "2022-07-18", 2), "DIF0458": ("PARA0007", "2024-12-30", 1),
               "DIF0611": ("PARA0094", "2025-12-22", 2), "DIF0749": ("PARA0091", "2026-11-09", 1)}
    c["TG : lignes témoins identiques à l'original"] = all(
        tuple(tg.loc[idx[k], ["code_produit", "date_debut", "nb_semaines"]]) == v for k, v in temoins.items())
    fd = t["fait_diffusions"]
    c["TG : libellés campagne (ex. DIF0458 = Soins visage - 2024-S01)"] = (
        fd.loc[fd["id_diffusion_source"].eq("DIF0458") & fd["source_fichier"].eq("diffusion_toutes_TG.csv"),
               "campagne"].iat[0] == "Soins visage - 2024-S01")

    c["Faits -> dim_produit : toutes les clés existent"] = all(
        t[n]["code_produit"].isin(t["dim_produit"]["code_produit"]).all()
        for n in ["fait_ventes_stock", "fait_commandes", "fait_receptions", "fait_diffusions"])
    c["Réceptions -> commandes : chaque réception pointe une commande"] = (
        t["fait_receptions"]["num_commande"].isin(t["fait_commandes"]["num_commande"]).all())

    rec = t["fait_receptions"].groupby(["semaine_reception", "code_produit"])["qte_recue"].sum()
    v = t["fait_ventes_stock"].set_index(["semaine", "code_produit"])
    qr = rec.reindex(v.index, fill_value=0)
    c["Stock reconstruit via jointure : début + reçu - vendu = fin"] = (
        (v["stock_debut"] + qr - v["qte_vendue"]) == v["stock_fin"]).all()
    c["Clé fait_ventes_stock (semaine, produit) unique"] = not v.index.duplicated().any()
    return {k: bool(ok) for k, ok in c.items()}


# ---------- Orchestration ----------
def construire_etoile(chemin_historique: Path = config.FICHIER_HISTORIQUE,
                      chemin_tg: Path = config.FICHIER_TG_COMPACT):
    """Construit toutes les tables. Retourne (tables, contrôles)."""
    h = lire_historique(chemin_historique)
    tg = lire_tg_compact(chemin_tg)

    dim_produit = construire_dim_produit(h)
    dim_emplacement = construire_dim_emplacement(dim_produit)
    fait_commandes = construire_fait_commandes(h)
    fait_receptions, controle_receptions = construire_fait_receptions(h, fait_commandes)

    tables = {
        "dim_produit": dim_produit,
        "dim_fournisseur": construire_dim_fournisseur(dim_produit),
        "dim_temps": construire_dim_temps(h),
        "dim_emplacement": dim_emplacement,
        "fait_ventes_stock": construire_fait_ventes_stock(h),
        "fait_commandes": fait_commandes,
        "fait_receptions": fait_receptions,
        "fait_diffusions": construire_fait_diffusions(tg, dim_produit, dim_emplacement),
    }
    controles = {"Réceptions : qte_recue = somme des commandes livrées": controle_receptions}
    controles.update(controler(tables, tg))
    return tables, controles


def exporter(tables: dict, dossier: Path = config.DOSSIER_PROCESSED) -> None:
    for nom, t in tables.items():
        ecrire_csv(t, Path(dossier) / f"{nom}.csv", excel=False)
