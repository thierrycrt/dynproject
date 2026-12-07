"""Construction du schéma en étoile 3 pharmacies à partir des sources (bronze -> silver).

Entrées (data/raw/3PH_historique5ans, jamais modifiées) : exports « logiciel de gestion officinale »
  référentiel : pharmacies, fournisseurs, produits, tarifs, assortiment, tetes_de_gondole
  marketing   : diffusions_tg
  ventes      : ventes (tickets) + lignes_vente ; manquants (demandes non servies)
  stock       : stock_initial ; commandes + lignes_commande ; receptions + lignes_reception

Sorties (data/processed) :
  dimensions : dim_pharmacie, dim_produit, dim_fournisseur, dim_temps (semaine), dim_date (jour),
               dim_emplacement (10 TG par pharmacie), dim_tarif (prix historisés), dim_assortiment
  faits      : fait_tickets, fait_lignes_vente, fait_manquants, fait_commandes, fait_receptions,
               fait_diffusions, fait_ventes_stock (pharmacie x produit x semaine, reconstruit)
  dans la base SQLite dynamics.db (avec index, voir chargement.INDEX) et en CSV.

La clé d'un produit vendu est toujours (code_pharmacie, code_produit) : chaque pharmacie a son
assortiment (150 produits sur 200) et ses prix.

Le stock n'existe pas dans les sources : il est RECONSTRUIT
    stock_fin(s) = stock_initial + cumul des quantités reçues - cumul des quantités vendues
et la demande aussi : demande = vendu + manquants (demandes non servies notées au comptoir).

Usage : tables, controles = construire_etoile() ; exporter(tables)
"""
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .chargement import INDEX, chemin_base, ecrire_base, ecrire_csv

SOURCES = ["pharmacies", "fournisseurs", "produits", "tarifs", "assortiment", "tetes_de_gondole",
           "diffusions_tg", "stock_initial", "ventes", "lignes_vente", "manquants", "commandes",
           "lignes_commande", "receptions", "lignes_reception"]

# ---------- 1. Lecture ----------
def lire_sources(dossier: Path = config.DOSSIER_SOURCES) -> dict:
    s = {n: pd.read_csv(Path(dossier) / f"{n}.csv", sep=config.CSV_SEP, decimal=config.CSV_DECIMAL,
                        dtype={"ean13": str, "code_postal": str}, keep_default_na=False, na_values=[""])
         for n in SOURCES}
    for n, cols in {"ventes": ["date_heure"], "manquants": ["date"], "commandes": ["date_commande"],
                    "lignes_commande": ["date_livraison_prevue"], "receptions": ["date_reception"],
                    "lignes_reception": ["date_peremption"], "diffusions_tg": ["date_debut"],
                    "tarifs": ["date_debut", "date_fin"], "stock_initial": ["date_inventaire"]}.items():
        for c in cols:
            s[n][c] = pd.to_datetime(s[n][c])
    return s


def lundi(dates: pd.Series) -> pd.Series:
    """La semaine d'une date = le lundi de cette semaine (même convention que dim_temps)."""
    d = pd.to_datetime(dates).dt.normalize()
    return d - pd.to_timedelta(d.dt.weekday, unit="D")


# ---------- 2. Dimensions ----------
def construire_dimensions(s: dict) -> dict:
    prod = s["produits"].copy()
    four = (s["fournisseurs"]
            .merge(prod.groupby("code_fournisseur").agg(nb_produits=("code_produit", "count"),
                                                        delai_min_sem=("delai_standard_sem", "min"),
                                                        delai_max_sem=("delai_standard_sem", "max")).reset_index(),
                   on="code_fournisseur", how="left"))
    jours = pd.Series(pd.date_range(s["ventes"]["date_heure"].min().normalize(),
                                    s["ventes"]["date_heure"].max().normalize(), freq="D"))
    jours = jours[jours.dt.weekday < 6].reset_index(drop=True)
    noms_jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    dim_date = pd.DataFrame({"date": jours, "semaine": lundi(jours), "jour_semaine": jours.dt.weekday.map(
        dict(enumerate(noms_jours))), "annee": jours.dt.year, "mois": jours.dt.month,
        "trimestre": jours.dt.quarter})
    sem = pd.Series(sorted(dim_date["semaine"].unique()))
    iso = sem.dt.isocalendar()
    dim_temps = pd.DataFrame({"semaine": sem, "annee": sem.dt.year, "mois": sem.dt.month,
                              "trimestre": sem.dt.quarter, "annee_iso": iso["year"].astype(int).values,
                              "num_semaine": iso["week"].astype(int).values})
    emp = s["tetes_de_gondole"].assign(type_emplacement="Tête de gondole")[
        ["code_pharmacie", "id_emplacement", "type_emplacement", "libelle", "categorie"]]
    tarif = s["tarifs"].copy()
    assort = s["assortiment"].merge(prod[["code_produit", "categorie"]], on="code_produit")
    return {"dim_pharmacie": s["pharmacies"].copy(), "dim_produit": prod, "dim_fournisseur": four,
            "dim_temps": dim_temps, "dim_date": dim_date, "dim_emplacement": emp, "dim_tarif": tarif,
            "dim_assortiment": assort}


# ---------- 3. Faits ----------
def construire_fait_tickets(s: dict) -> pd.DataFrame:
    v = s["ventes"].copy()
    v["date"] = v["date_heure"].dt.normalize()
    v["semaine"] = lundi(v["date"])
    v["heure"] = v["date_heure"].dt.hour
    v["nb_lignes"] = v["id_vente"].map(s["lignes_vente"].groupby("id_vente").size()).fillna(0).astype(int)
    return v[["id_vente", "code_pharmacie", "date_heure", "date", "semaine", "heure", "num_caisse",
              "code_operateur", "mode_paiement", "nb_lignes", "nb_articles", "montant_ttc"]]


def construire_fait_lignes_vente(s: dict, tickets: pd.DataFrame) -> pd.DataFrame:
    lv = s["lignes_vente"].merge(tickets[["id_vente", "date", "semaine"]], on="id_vente", how="left")
    return lv[["id_ligne_vente", "id_vente", "num_ligne", "code_pharmacie", "date", "semaine", "code_produit",
               "quantite", "prix_unitaire_ttc", "montant_ttc", "taux_tva", "montant_ht"]]


def construire_fait_manquants(s: dict) -> pd.DataFrame:
    m = s["manquants"].copy()
    m["semaine"] = lundi(m["date"])
    return m[["code_pharmacie", "code_produit", "date", "semaine", "quantite_non_servie"]]


def construire_fait_commandes(s: dict) -> pd.DataFrame:
    """1 ligne = 1 ligne de commande (un produit d'une commande fournisseur)."""
    c = s["lignes_commande"].merge(s["commandes"][["num_commande", "code_fournisseur", "date_commande", "statut"]],
                                   on="num_commande", how="left")
    c["semaine_commande"] = lundi(c["date_commande"])
    return c[["id_ligne_commande", "num_commande", "code_pharmacie", "code_fournisseur", "code_produit",
              "date_commande", "semaine_commande", "quantite_commandee", "prix_achat_ht", "montant_ht",
              "date_livraison_prevue", "statut"]]


def construire_fait_receptions(s: dict, commandes: pd.DataFrame) -> pd.DataFrame:
    """1 ligne = 1 ligne de commande reçue, avec le retard en semaines (0 = à l'heure)."""
    r = (s["lignes_reception"]
         .merge(s["receptions"][["num_reception", "num_bl", "code_fournisseur", "date_reception"]],
                on="num_reception", how="left")
         .merge(commandes[["id_ligne_commande", "num_commande", "date_livraison_prevue"]],
                on="id_ligne_commande", how="left"))
    r["semaine_reception"] = lundi(r["date_reception"])
    r["retard_sem"] = ((r["date_reception"] - r["date_livraison_prevue"]).dt.days // 7).astype("Int64")
    r["montant_ht"] = (r["quantite_recue"] * r["prix_achat_ht"]).round(2)
    return r[["id_ligne_reception", "num_reception", "num_bl", "id_ligne_commande", "num_commande", "code_pharmacie",
              "code_fournisseur", "code_produit", "date_reception", "semaine_reception", "quantite_recue",
              "prix_achat_ht", "montant_ht", "retard_sem", "num_lot", "date_peremption"]]


def construire_fait_diffusions(s: dict, dim_produit: pd.DataFrame) -> pd.DataFrame:
    d = s["diffusions_tg"].copy()
    d["date_fin"] = d["date_debut"] + pd.to_timedelta(d["nb_semaines"] * 7 - 1, unit="D")
    d["categorie"] = d["code_produit"].map(dim_produit.set_index("code_produit")["categorie"])
    return d[["id_diffusion", "code_pharmacie", "id_emplacement", "code_produit", "categorie", "date_debut",
              "date_fin", "nb_semaines", "campagne"]]


def prix_en_vigueur(tarif: pd.DataFrame, cles: pd.DataFrame, date_col: str, colonne: str) -> pd.Series:
    """Le prix (colonne de dim_tarif) en vigueur à la date date_col, pour chaque ligne de cles."""
    t = tarif.sort_values("date_debut")
    x = cles[["code_pharmacie", "code_produit", date_col]].reset_index().sort_values(date_col)
    m = pd.merge_asof(x, t[["code_pharmacie", "code_produit", "date_debut", colonne]],
                      left_on=date_col, right_on="date_debut", by=["code_pharmacie", "code_produit"])
    return m.set_index("index")[colonne].reindex(cles.index)


def construire_fait_ventes_stock(s: dict, dims: dict, lignes: pd.DataFrame, manquants: pd.DataFrame,
                                 commandes: pd.DataFrame, receptions: pd.DataFrame) -> pd.DataFrame:
    """Grain pharmacie x produit x semaine, pour les produits de l'assortiment de chaque pharmacie.

    Toutes les semaines sont présentes (y compris sans vente) : la grille est assortiment x dim_temps.
    """
    cle = ["code_pharmacie", "code_produit", "semaine"]
    grille = (dims["dim_assortiment"][["code_pharmacie", "code_produit"]]
              .merge(dims["dim_temps"][["semaine"]], how="cross").sort_values(cle).reset_index(drop=True))
    v = lignes.groupby(cle).agg(qte_vendue=("quantite", "sum"), ca_ttc=("montant_ttc", "sum"),
                                ca_ht=("montant_ht", "sum"))
    p = manquants.groupby(cle)["quantite_non_servie"].sum().rename("ventes_perdues")
    r = (receptions.rename(columns={"semaine_reception": "semaine"})
         .groupby(cle)["quantite_recue"].sum().rename("qte_recue"))
    c = (commandes.rename(columns={"semaine_commande": "semaine"})
         .groupby(cle)["quantite_commandee"].sum().rename("qte_commandee"))
    f = grille.join(v, on=cle).join(p, on=cle).join(r, on=cle).join(c, on=cle)
    f[["qte_vendue", "ventes_perdues", "qte_recue", "qte_commandee"]] = (
        f[["qte_vendue", "ventes_perdues", "qte_recue", "qte_commandee"]].fillna(0).astype(int))
    f[["ca_ttc", "ca_ht"]] = f[["ca_ttc", "ca_ht"]].fillna(0.0).round(2)

    s0 = s["stock_initial"].set_index(["code_pharmacie", "code_produit"])["quantite"]
    g = f.groupby(["code_pharmacie", "code_produit"])
    f["stock_fin"] = (f.set_index(["code_pharmacie", "code_produit"]).index.map(s0).to_numpy()
                      + g["qte_recue"].cumsum() - g["qte_vendue"].cumsum())
    f["stock_debut"] = f["stock_fin"] - f["qte_recue"] + f["qte_vendue"]
    f["en_cours_fournisseur"] = g["qte_commandee"].cumsum() - g["qte_recue"].cumsum()
    f["demande"] = f["qte_vendue"] + f["ventes_perdues"]
    f["rupture"] = (f["ventes_perdues"] > 0).astype(int)
    f["samedi"] = f["semaine"] + pd.Timedelta(days=5)
    f["valeur_stock_ht"] = (f["stock_fin"] * prix_en_vigueur(dims["dim_tarif"], f, "samedi", "prix_achat_ht")).round(2)
    return f[["code_pharmacie", "code_produit", "semaine", "stock_debut", "qte_recue", "demande", "qte_vendue",
              "ventes_perdues", "stock_fin", "qte_commandee", "en_cours_fournisseur", "rupture", "ca_ttc", "ca_ht",
              "valeur_stock_ht"]]


# ---------- 4. Contrôles d'intégrité ----------
def controler(t: dict) -> dict:
    """Rend {libellé du contrôle: True / False}."""
    tk, lv, mq = t["fait_tickets"], t["fait_lignes_vente"], t["fait_manquants"]
    cmd, rec, dif, vs = t["fait_commandes"], t["fait_receptions"], t["fait_diffusions"], t["fait_ventes_stock"]
    prod = t["dim_produit"].set_index("code_produit")
    assort = set(map(tuple, t["dim_assortiment"][["code_pharmacie", "code_produit"]].to_numpy()))
    c = {}

    # Clés
    for nom, cols in INDEX.items():
        c[f"{nom} : clé ({cols}) unique"] = not t[nom].duplicated([x.strip() for x in cols.split(",")]).any()

    # Clés étrangères
    c["Assortiment : 150 produits par pharmacie"] = (t["dim_assortiment"].groupby("code_pharmacie").size() == 150).all()
    c["Faits -> assortiment : chaque produit vendu/commandé/manquant/diffusé est référencé dans la pharmacie"] = all(
        set(map(tuple, t[n][["code_pharmacie", "code_produit"]].drop_duplicates().to_numpy())) <= assort
        for n in ["fait_lignes_vente", "fait_manquants", "fait_commandes", "fait_receptions", "fait_diffusions"])
    c["Lignes de vente -> tickets de la même pharmacie"] = lv.merge(
        tk[["id_vente", "code_pharmacie"]], on="id_vente", how="left", suffixes=("", "_t")).eval(
        "code_pharmacie == code_pharmacie_t").all()
    rc = rec.merge(cmd[["id_ligne_commande", "code_pharmacie", "code_produit", "code_fournisseur", "date_commande",
                        "quantite_commandee"]], on="id_ligne_commande", how="left", suffixes=("", "_c"))
    c["Réceptions -> lignes de commande : même pharmacie, produit et fournisseur"] = (
        (rc["code_pharmacie"] == rc["code_pharmacie_c"]) & (rc["code_produit"] == rc["code_produit_c"])
        & (rc["code_fournisseur"] == rc["code_fournisseur_c"])).all()
    c["Réceptions : une ligne de commande reçue une seule fois, après la commande, sans excédent"] = (
        rec["id_ligne_commande"].is_unique and (rc["date_reception"] > rc["date_commande"]).all()
        and (rc["quantite_recue"] <= rc["quantite_commandee"]).all())
    emp = t["dim_emplacement"]
    de = dif.merge(emp, on=["code_pharmacie", "id_emplacement"], how="left", suffixes=("", "_tg"))
    c["Diffusions -> TG existante de la pharmacie, de la catégorie du produit"] = (
        de["type_emplacement"].notna() & (de["categorie"] == de["categorie_tg"])).all()
    c["10 têtes de gondole par pharmacie"] = (emp.groupby("code_pharmacie").size() == 10).all()

    # Montants
    tot = lv.groupby("id_vente").agg(q=("quantite", "sum"), m=("montant_ttc", "sum")).reindex(tk["id_vente"])
    c["Ticket : montant et nb d'articles = somme des lignes"] = (
        np.allclose(tk["montant_ttc"], tot["m"], atol=0.011)
        and (tk["nb_articles"].to_numpy() == tot["q"].to_numpy()).all())
    c["Ligne : montant_ttc = quantité x prix unitaire ; HT = TTC / (1 + TVA)"] = (
        np.allclose(lv["montant_ttc"], (lv["quantite"] * lv["prix_unitaire_ttc"]).round(2), atol=0.011)
        and np.allclose(lv["montant_ht"], (lv["montant_ttc"] / (1 + lv["taux_tva"] / 100)).round(2), atol=0.011))
    pu = lv[["code_pharmacie", "code_produit", "date", "prix_unitaire_ttc"]].drop_duplicates(
        ["code_pharmacie", "code_produit", "date"])
    c["Ligne : prix unitaire = tarif en vigueur de la pharmacie"] = np.allclose(
        pu["prix_unitaire_ttc"], prix_en_vigueur(t["dim_tarif"], pu, "date", "prix_vente_ttc"))
    c["Commande : quantité multiple du conditionnement"] = (
        cmd["quantite_commandee"] % cmd["code_produit"].map(prod["conditionnement"]) == 0).all()

    # Calendrier
    c["Tickets du lundi au samedi, de 8h30 à 19h30"] = (
        (tk["date_heure"].dt.weekday < 6).all()
        and (tk["date_heure"].dt.strftime("%H:%M").between("08:30", "19:29")).all())
    c["Commandes le samedi, réceptions le lundi"] = (
        (cmd["date_commande"].dt.weekday == 5).all() and (rec["date_reception"].dt.weekday == 0).all())

    # Règles de gestion du stock (reconstruit)
    c["Stock : jamais négatif"] = (vs["stock_fin"] >= 0).all() and (vs["stock_debut"] >= 0).all()
    c["Stock : début + reçu - vendu = fin ; début(s) = fin(s-1)"] = (
        (vs["stock_debut"] + vs["qte_recue"] - vs["qte_vendue"] == vs["stock_fin"]).all()
        and (vs.groupby(["code_pharmacie", "code_produit"])["stock_fin"].shift().dropna()
             == vs.loc[vs.groupby(["code_pharmacie", "code_produit"]).cumcount() > 0, "stock_debut"]).all())
    c["Ventes : vendu = min(demande, stock disponible) ; rupture = (perdues > 0)"] = (
        (vs["qte_vendue"] == np.minimum(vs["demande"], vs["stock_debut"] + vs["qte_recue"])).all()
        and (vs["rupture"] == (vs["ventes_perdues"] > 0).astype(int)).all())
    # un manquant n'est possible que si le stock est épuisé : plus aucune vente du produit ensuite dans la semaine
    dern = lv.groupby(["code_pharmacie", "code_produit", "semaine"])["date"].max()
    prem_mq = mq.groupby(["code_pharmacie", "code_produit", "semaine"])["date"].min()
    j = prem_mq.to_frame("mq").join(dern.rename("vente"), how="left")
    c["Manquants : aucune vente du produit après le 1er manquant de la semaine"] = (
        j["vente"].isna() | (j["vente"] <= j["mq"])).all()
    c["En-cours fournisseur jamais négatif"] = (vs["en_cours_fournisseur"] >= 0).all()
    return {k: bool(ok) for k, ok in c.items()}


# ---------- 5. Orchestration ----------
def construire_etoile(dossier: Path = config.DOSSIER_SOURCES):
    """Construit toutes les tables. Rend (tables, contrôles)."""
    s = lire_sources(dossier)
    dims = construire_dimensions(s)
    tickets = construire_fait_tickets(s)
    lignes = construire_fait_lignes_vente(s, tickets)
    manquants = construire_fait_manquants(s)
    commandes = construire_fait_commandes(s)
    receptions = construire_fait_receptions(s, commandes)
    tables = {**dims,
              "fait_tickets": tickets, "fait_lignes_vente": lignes, "fait_manquants": manquants,
              "fait_commandes": commandes, "fait_receptions": receptions,
              "fait_diffusions": construire_fait_diffusions(s, dims["dim_produit"]),
              "fait_ventes_stock": construire_fait_ventes_stock(s, dims, lignes, manquants, commandes, receptions)}
    return tables, controler(tables)


def exporter(tables: dict, dossier: Path = config.DOSSIER_PROCESSED) -> Path:
    """Écrit les tables dans la base SQLite et en CSV. Rend le chemin de la base."""
    for nom, t in tables.items():
        ecrire_csv(t, Path(dossier) / f"{nom}.csv")
    return ecrire_base(tables, chemin_base(dossier))
