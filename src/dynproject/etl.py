"""Construction du schéma en étoile à partir des données brutes (bronze -> silver).

Entrées (data/raw, jamais modifiées) :
  historique_parapharmacie_5ans_v2.csv  1 ligne = produit x semaine, toutes les infos mélangées
  tg_compact_v2.txt                     diffusions en tête de gondole, « date:codes », * = 2 semaines
  tetes_de_gondole.csv                  les TG qui existent : id_emplacement ; categorie
  diffusions_vitrine.csv                les diffusions en vitrine

Sorties (data/processed) :
  dimensions : dim_produit, dim_fournisseur, dim_temps, dim_emplacement
  faits      : fait_ventes_stock, fait_commandes, fait_receptions, fait_diffusions
  stockées dans la base SQLite dynamics.db (avec index) et en CSV (pour un tableur)

Usage : tables, controles = construire_etoile() ; exporter(tables)
"""
from pathlib import Path

import pandas as pd

from . import config
from .chargement import chemin_base, ecrire_base, ecrire_csv


# ---------- 1. Lecture des fichiers bruts ----------
def lire_historique(chemin: Path = config.FICHIER_HISTORIQUE) -> pd.DataFrame:
    h = pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL)
    h["semaine"] = pd.to_datetime(h["semaine"])
    return h


def lire_tg_compact(chemin: Path = config.FICHIER_TG_COMPACT) -> pd.DataFrame:
    """« 2022-01-17:38*,45 » -> 2 lignes : PARA0038 pendant 2 semaines, PARA0045 pendant 1 semaine."""
    lignes = []
    for ligne in Path(chemin).read_text(encoding="utf-8").split():
        date, codes = ligne.split(":")
        for c in codes.split(","):
            lignes.append({"date_debut": pd.Timestamp(date),
                           "code_produit": f"PARA{int(c.rstrip('*')):04d}",
                           "nb_semaines": 2 if c.endswith("*") else 1})
    return pd.DataFrame(lignes)


def lire_csv_brut(chemin: Path) -> pd.DataFrame:
    return pd.read_csv(chemin, sep=config.CSV_SEP)


# ---------- 2. Dimensions ----------
def construire_dim_produit(h: pd.DataFrame) -> pd.DataFrame:
    """Les attributs qui ne changent pas d'une semaine à l'autre, une fois par produit."""
    dim = (h[["code_produit", "libelle", "categorie", "marque", "fournisseur", "delai_standard_sem",
              "conditionnement", "prix_achat_ht", "prix_vente_ttc"]]
           .drop_duplicates()
           .rename(columns={"fournisseur": "code_fournisseur"})
           .sort_values("code_produit").reset_index(drop=True))
    if not dim["code_produit"].is_unique:
        raise ValueError("un produit a des attributs différents selon les semaines")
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
    return pd.DataFrame({"semaine": sem.dt.date, "annee": sem.dt.year, "mois": sem.dt.month,
                         "trimestre": sem.dt.quarter, "annee_iso": iso["year"].astype(int).values,
                         "num_semaine": iso["week"].astype(int).values})


def construire_dim_emplacement(tetes_de_gondole: pd.DataFrame) -> pd.DataFrame:
    """Les TG déclarées dans tetes_de_gondole.csv, plus la vitrine."""
    tg = tetes_de_gondole.assign(type_emplacement="Tête de gondole",
                                 libelle="TG " + tetes_de_gondole["categorie"])
    vitrine = pd.DataFrame([{"id_emplacement": "VIT01", "type_emplacement": "Vitrine",
                             "libelle": "Vitrine", "categorie": None}])
    return pd.concat([tg, vitrine], ignore_index=True)[["id_emplacement", "type_emplacement", "libelle",
                                                        "categorie"]]


# ---------- 3. Faits ----------
def construire_fait_ventes_stock(h: pd.DataFrame) -> pd.DataFrame:
    return h[["semaine", "code_produit", "promo", "stock_debut", "demande", "qte_vendue", "ventes_perdues",
              "stock_fin", "en_cours_fournisseur", "rupture", "ca_ttc", "valeur_stock_ht"]].copy()


def construire_fait_commandes(h: pd.DataFrame) -> pd.DataFrame:
    return (h.loc[h["num_commande"].notna(),
                  ["num_commande", "semaine", "code_produit", "qte_commandee", "date_reception_prevue"]]
            .rename(columns={"semaine": "semaine_commande"}).reset_index(drop=True))


def construire_fait_receptions(h: pd.DataFrame, fait_commandes: pd.DataFrame) -> pd.DataFrame:
    """1 ligne par commande reçue.

    Quand deux commandes arrivent la même semaine, la cellule contient « CMD_a;CMD_b »
    (violation de la 1re forme normale) : on éclate la cellule en deux lignes avec explode().
    Chaque ligne reçoit la quantité de sa commande.
    """
    r = h.loc[h["num_reception"].notna(), ["num_reception", "commandes_receptionnees", "semaine",
                                          "code_produit"]].copy()
    r["num_commande"] = r["commandes_receptionnees"].str.split(";")
    rec = (r.explode("num_commande")
           .rename(columns={"semaine": "semaine_reception"})
           [["num_reception", "num_commande", "semaine_reception", "code_produit"]]
           .reset_index(drop=True))
    rec["qte_recue"] = rec["num_commande"].map(fait_commandes.set_index("num_commande")["qte_commandee"])
    return rec


def construire_fait_diffusions(tg: pd.DataFrame, vitrine: pd.DataFrame, dim_produit: pd.DataFrame,
                               dim_emplacement: pd.DataFrame) -> pd.DataFrame:
    """Diffusions TG (l'emplacement = la TG de la catégorie du produit) + diffusions vitrine."""
    tg = (tg.merge(dim_produit[["code_produit", "categorie"]], on="code_produit", how="left")
            .merge(dim_emplacement[["id_emplacement", "categorie"]], on="categorie", how="left"))
    iso = tg["date_debut"].dt.isocalendar()
    tg["campagne"] = (tg["categorie"] + " - " + iso["year"].astype(str) + "-S"
                      + iso["week"].astype(int).map("{:02d}".format))
    vit = vitrine.assign(date_debut=pd.to_datetime(vitrine["date_debut"]))

    fd = pd.concat([tg.assign(source="tg_compact"), vit.assign(source="diffusions_vitrine")], ignore_index=True)
    fd = fd.sort_values(["date_debut", "id_emplacement", "code_produit"]).reset_index(drop=True)
    fd["id_diffusion"] = [f"D{i:05d}" for i in range(1, len(fd) + 1)]
    fd["date_fin"] = fd["date_debut"] + pd.to_timedelta(fd["nb_semaines"] * 7 - 1, unit="D")
    fd["ecran"] = "Pulse"
    return fd[["id_diffusion", "code_produit", "id_emplacement", "date_debut", "date_fin", "nb_semaines",
               "campagne", "ecran", "source"]]


# ---------- 4. Contrôles d'intégrité ----------
def controler(t: dict) -> dict:
    """Vérifie que le schéma est cohérent. Rend {libellé du contrôle: True / False}."""
    v, cmd, rec, dif = t["fait_ventes_stock"], t["fait_commandes"], t["fait_receptions"], t["fait_diffusions"]
    prod = t["dim_produit"].set_index("code_produit")
    c = {}

    # Clés
    c["fait_ventes_stock : (semaine, produit) unique"] = not v.duplicated(["semaine", "code_produit"]).any()
    c["fait_commandes : num_commande unique"] = cmd["num_commande"].is_unique
    c["fait_receptions : (réception, commande) unique"] = not rec.duplicated(["num_reception", "num_commande"]).any()
    c["fait_diffusions : id_diffusion unique"] = dif["id_diffusion"].is_unique

    # Clés étrangères : chaque fait pointe vers une ligne de dimension qui existe
    c["Faits -> dim_produit : tous les produits existent"] = all(
        t[n]["code_produit"].isin(prod.index).all()
        for n in ["fait_ventes_stock", "fait_commandes", "fait_receptions", "fait_diffusions"])
    c["Réceptions -> commandes : chaque réception pointe une commande"] = rec["num_commande"].isin(
        cmd["num_commande"]).all()
    c["Diffusions -> dim_emplacement : chaque diffusion a un emplacement existant"] = dif["id_emplacement"].isin(
        t["dim_emplacement"]["id_emplacement"]).all()

    # Règles de gestion
    q_rec = (rec.groupby(["semaine_reception", "code_produit"])["qte_recue"].sum()
             .rename_axis(["semaine", "code_produit"]))
    vv = v.set_index(["semaine", "code_produit"])
    recu = q_rec.reindex(vv.index, fill_value=0)
    c["Stock : début + reçu - vendu = fin (via la jointure réceptions)"] = (
        (vv["stock_debut"] + recu - vv["qte_vendue"]) == vv["stock_fin"]).all()
    c["Ventes : vendu = min(demande, stock disponible)"] = (
        vv["qte_vendue"] == vv["demande"].clip(upper=vv["stock_debut"] + recu)).all()
    c["Ventes : perdues = demande - vendu, rupture = (perdues > 0)"] = (
        (vv["ventes_perdues"] == vv["demande"] - vv["qte_vendue"]).all()
        and (vv["rupture"] == (vv["ventes_perdues"] > 0).astype(int)).all())
    prix = v["code_produit"].map(prod["prix_vente_ttc"])
    c["CA : ca_ttc = qte_vendue x prix_vente_ttc"] = (
        ((v["qte_vendue"] * prix).round(2) - v["ca_ttc"]).abs().max() < 0.01)
    c["Commandes : quantité multiple du conditionnement"] = (
        cmd["qte_commandee"] % cmd["code_produit"].map(prod["conditionnement"]) == 0).all()
    return {k: bool(ok) for k, ok in c.items()}


# ---------- 5. Orchestration ----------
def construire_etoile(chemin_historique: Path = config.FICHIER_HISTORIQUE,
                      chemin_tg: Path = config.FICHIER_TG_COMPACT,
                      chemin_tetes: Path = config.FICHIER_TETES_DE_GONDOLE,
                      chemin_vitrine: Path = config.FICHIER_DIFFUSIONS_VITRINE):
    """Construit toutes les tables. Rend (tables, contrôles)."""
    h = lire_historique(chemin_historique)
    dim_produit = construire_dim_produit(h)
    dim_emplacement = construire_dim_emplacement(lire_csv_brut(chemin_tetes))
    fait_commandes = construire_fait_commandes(h)
    tables = {
        "dim_produit": dim_produit,
        "dim_fournisseur": construire_dim_fournisseur(dim_produit),
        "dim_temps": construire_dim_temps(h),
        "dim_emplacement": dim_emplacement,
        "fait_ventes_stock": construire_fait_ventes_stock(h),
        "fait_commandes": fait_commandes,
        "fait_receptions": construire_fait_receptions(h, fait_commandes),
        "fait_diffusions": construire_fait_diffusions(lire_tg_compact(chemin_tg), lire_csv_brut(chemin_vitrine),
                                                      dim_produit, dim_emplacement),
    }
    return tables, controler(tables)


def exporter(tables: dict, dossier: Path = config.DOSSIER_PROCESSED) -> Path:
    """Écrit les tables dans la base SQLite et en CSV. Rend le chemin de la base."""
    for nom, t in tables.items():
        ecrire_csv(t, Path(dossier) / f"{nom}.csv")
    return ecrire_base(tables, chemin_base(dossier))
