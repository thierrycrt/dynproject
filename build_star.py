"""Construit un schéma en étoile à partir des 3 fichiers du projet Dynamics.

Entrées (jamais modifiées) :
  historique_parapharmacie_5ans.csv  (1 ligne = produit x semaine)
  diffusion.csv                       (2 diffusions vitrine)
  diffusion_toutes_TG.csv             (749 diffusions en tête de gondole)

Sorties (dossier out/) : 5 dimensions + 4 tables de faits, format CSV français (; et ,).
Usage : python build_star.py <historique.csv> <tg_compact.txt> <dossier_sortie>
"""
import sys
from pathlib import Path

import pandas as pd

hist_path, tg_path, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)

h = pd.read_csv(hist_path, sep=";", decimal=",")
h["semaine"] = pd.to_datetime(h["semaine"])

# ---------- Dimensions ----------
dim_produit = (
    h[["code_produit", "libelle", "categorie", "marque", "fournisseur",
       "delai_standard_sem", "conditionnement", "prix_achat_ht", "prix_vente_ttc"]]
    .drop_duplicates()
    .rename(columns={"fournisseur": "code_fournisseur"})
    .sort_values("code_produit")
    .reset_index(drop=True)
)
assert dim_produit["code_produit"].is_unique, "un produit a plusieurs versions d'attributs"

dim_fournisseur = (
    dim_produit.groupby("code_fournisseur")
    .agg(nb_produits=("code_produit", "count"),
         delai_min_sem=("delai_standard_sem", "min"),
         delai_max_sem=("delai_standard_sem", "max"))
    .reset_index()
)

sem = pd.Series(sorted(h["semaine"].unique()))
iso = sem.dt.isocalendar()
dim_temps = pd.DataFrame({
    "semaine": sem.dt.date,
    "annee": sem.dt.year,
    "num_semaine": iso["week"].astype(int).values,
    "mois": sem.dt.month,
    "trimestre": sem.dt.quarter,
    "annee_iso": iso["year"].astype(int).values,
})

cats = sorted(dim_produit["categorie"].unique())
dim_emplacement = pd.DataFrame(
    [{"id_emplacement": f"TG{i:02d}", "type_emplacement": "Tête de gondole",
      "libelle": f"TG {c}", "categorie": c} for i, c in enumerate(cats, 1)]
    + [{"id_emplacement": "VIT01", "type_emplacement": "Vitrine",
        "libelle": "Vitrine", "categorie": None}]
)

# ---------- Faits ----------
fait_ventes_stock = h[[
    "semaine", "code_produit", "promo", "stock_debut", "demande", "qte_vendue",
    "ventes_perdues", "stock_fin", "en_cours_fournisseur", "rupture",
    "ca_ttc", "valeur_stock_ht",
]].copy()

fait_commandes = (
    h.loc[h["num_commande"].notna(),
          ["num_commande", "semaine", "code_produit", "qte_commandee", "date_reception_prevue"]]
    .rename(columns={"semaine": "semaine_commande"})
)

# 242 cellules contiennent 2 réceptions "REC1;REC2" (violation de la 1re forme normale) :
# on éclate en 1 ligne par réception. Chaque réception livre la quantité exacte de sa commande
# (vérifié : qte_recue de la semaine = somme des qte_commandee concernées, 100 % des cas).
r = h.loc[h["num_reception"].notna(), ["num_reception", "commandes_receptionnees", "semaine", "code_produit", "qte_recue"]].copy()
checks_pre = {}
r["num_reception"] = r["num_reception"].str.split(";")
r["num_commande"] = r["commandes_receptionnees"].str.split(";")
qte_cmd = fait_commandes.set_index("num_commande")["qte_commandee"]
checks_pre["Réceptions : qte_recue = somme des commandes livrées"] = (
    r["num_commande"].apply(lambda l: qte_cmd.reindex(l).sum()) == r["qte_recue"]).all()
fait_receptions = (
    r.explode(["num_reception", "num_commande"])
    .rename(columns={"semaine": "semaine_reception"})
    [["num_reception", "num_commande", "semaine_reception", "code_produit"]]
    .reset_index(drop=True)
)
fait_receptions["qte_recue"] = qte_cmd.reindex(fait_receptions["num_commande"]).values

# Diffusions TG : reconstruites depuis la transcription compacte (date:codes, * = 2 semaines)
rows = []
for line in Path(tg_path).read_text().split():
    d, codes = line.split(":")
    for c in codes.split(","):
        nb = 2 if c.endswith("*") else 1
        rows.append({"date_debut": d, "code_produit": f"PARA{int(c.rstrip('*')):04d}", "nb_semaines": nb})
tg = pd.DataFrame(rows)
tg["id_diffusion"] = [f"DIF{i:04d}" for i in range(1, len(tg) + 1)]
tg = tg.merge(dim_produit[["code_produit", "categorie"]], on="code_produit", how="left")
tg = tg.merge(dim_emplacement[["id_emplacement", "categorie"]], on="categorie", how="left")
dd = pd.to_datetime(tg["date_debut"])
tg["campagne"] = tg["categorie"] + " - " + dd.dt.year.astype(str) + "-S" + dd.dt.isocalendar()["week"].astype(int).map("{:02d}".format).values
tg["source_fichier"] = "diffusion_toutes_TG.csv"

vit = pd.DataFrame({
    "id_diffusion": ["DIF0001", "DIF0002"],
    "code_produit": ["PARA0013", "PARA0013"],
    "id_emplacement": ["VIT01", "VIT01"],
    "date_debut": ["2026-06-15", "2026-08-10"],
    "nb_semaines": [1, 2],
    "campagne": ["Été 2026 - vague 1", "Été 2026 - vague 2"],
    "source_fichier": ["diffusion.csv", "diffusion.csv"],
})

fait_diffusions = pd.concat([tg, vit], ignore_index=True)
fait_diffusions["id_diffusion_source"] = fait_diffusions["id_diffusion"]
fait_diffusions["id_diffusion"] = [f"D{i:04d}" for i in range(1, len(fait_diffusions) + 1)]
fait_diffusions["date_fin"] = (pd.to_datetime(fait_diffusions["date_debut"])
                               + pd.to_timedelta(fait_diffusions["nb_semaines"] * 7 - 1, unit="D")).dt.date
fait_diffusions["ecran"] = "Pulse"
fait_diffusions["nb_passages_jour"] = 48
fait_diffusions["duree_spot_s"] = 15
fait_diffusions = fait_diffusions[[
    "id_diffusion", "id_diffusion_source", "source_fichier", "code_produit", "id_emplacement",
    "date_debut", "date_fin", "nb_semaines", "campagne", "ecran", "nb_passages_jour", "duree_spot_s",
]]

# ---------- Contrôles d'intégrité ----------
checks = dict(checks_pre)
checks["Réceptions : 1 ligne = 1 réception (clé unique)"] = fait_receptions["num_reception"].is_unique
checks["TG : 749 diffusions"] = len(tg) == 749
checks["TG : catégorie trouvée pour chaque produit"] = tg["id_emplacement"].notna().all()
n_same = tg.groupby(["id_emplacement", "date_debut"])["code_produit"].transform("count")
idx = {r: i for i, r in enumerate(tg["id_diffusion"])}
expected = {"DIF0014": 2, "DIF0024": 2, "DIF0075": 5, "DIF0180": 3, "DIF0332": 3, "DIF0453": 3, "DIF0001": 1}
checks["TG : nb_produits_meme_tg recalculé = valeurs d'origine (échantillon)"] = all(
    n_same.iloc[idx[k]] == v for k, v in expected.items())
spot = {"DIF0098": ("PARA0068", "2022-07-18", 2), "DIF0458": ("PARA0007", "2024-12-30", 1),
        "DIF0611": ("PARA0094", "2025-12-22", 2), "DIF0749": ("PARA0091", "2026-11-09", 1)}
checks["TG : lignes témoins identiques à l'original"] = all(
    tuple(tg.loc[idx[k], ["code_produit", "date_debut", "nb_semaines"]]) == v for k, v in spot.items())
checks["TG : libellés campagne (ex. DIF0458 = Soins visage - 2024-S01)"] = tg.loc[idx["DIF0458"], "campagne"] == "Soins visage - 2024-S01"
checks["Faits -> dim_produit : toutes les clés existent"] = all(
    t["code_produit"].isin(dim_produit["code_produit"]).all()
    for t in [fait_ventes_stock, fait_commandes, fait_receptions, fait_diffusions])
checks["Réceptions -> commandes : chaque réception pointe une commande"] = fait_receptions["num_commande"].isin(fait_commandes["num_commande"]).all()
rec = fait_receptions.groupby(["semaine_reception", "code_produit"])["qte_recue"].sum()
v = fait_ventes_stock.set_index(["semaine", "code_produit"])
qr = rec.reindex(v.index, fill_value=0)
checks["Stock reconstruit via jointure : début + reçu - vendu = fin"] = ((v["stock_debut"] + qr - v["qte_vendue"]) == v["stock_fin"]).all()
checks["Clé fait_ventes_stock (semaine, produit) unique"] = not v.index.duplicated().any()
for k, ok in checks.items():
    print(("OK  " if ok else "ÉCHEC ") + k)
assert all(checks.values())

# ---------- Export ----------
tables = {
    "dim_produit": dim_produit, "dim_fournisseur": dim_fournisseur, "dim_temps": dim_temps,
    "dim_emplacement": dim_emplacement, "fait_ventes_stock": fait_ventes_stock,
    "fait_commandes": fait_commandes, "fait_receptions": fait_receptions,
    "fait_diffusions": fait_diffusions,
}
for name, t in tables.items():
    t.to_csv(out / f"{name}.csv", sep=";", decimal=",", index=False, date_format="%Y-%m-%d")
    print(f"{name:20s} {len(t):6d} lignes x {t.shape[1]:2d} colonnes")
