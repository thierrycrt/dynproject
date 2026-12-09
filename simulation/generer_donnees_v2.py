"""Génère la version 2 des données brutes à partir de la version 1 (données simulées).

Ce que fait la v2 par rapport à la v1 :
  1. 100 nouveaux produits (PARA0101 à PARA0200), répartis dans les 13 catégories existantes ;
  2. une demande plus faible (volumes plus réalistes) : -10 % pour chaque produit, puis encore
     -15 % sur le total des 200 produits ;
  3. 8 têtes de gondole au lieu de 13 : les TG Allergies, Anti-moustiques, Bébé,
     Compléments alimentaires et Orthopédie sont retirées (les 5 moins performantes en v1).
     Leurs produits restent en vente et gardent leurs promos, mais ne sont plus jamais diffusés.

Toute la chaîne de stock est re-simulée semaine par semaine (commandes, réceptions, ruptures),
avec les règles relevées dans la v1, pour que les contrôles d'intégrité restent vrais.

Règles relevées dans la v1 (et reprises ici) :
  - qte_vendue = min(demande, stock_debut + qte_recue) ; ventes_perdues = demande - qte_vendue ;
  - rupture = 1 si ventes_perdues > 0 ;
  - ca_ttc = qte_vendue x prix_vente_ttc (pas de remise en promo) ; valeur_stock_ht = stock_fin x prix_achat_ht ;
  - une commande passée la semaine s est prévue en s + delai_standard_sem ; 94 % arrivent à l'heure,
    les autres avec 2 à 5 semaines de retard ; qte_commandee multiple du conditionnement ;
  - plusieurs commandes reçues la même semaine = une seule réception « CMD_a;CMD_b » ;
  - une promo fait monter la demande d'environ x1,77 ; chaque épisode de promo d'un produit dont la
    catégorie a une TG devient une diffusion sur cette TG (« simulé - aligné sur semaines promo »).

Entrées : data/raw/v1_original/historique_parapharmacie_5ans.csv
Sorties : data/raw/historique_parapharmacie_5ans_v2.csv, data/raw/tg_compact_v2.txt,
          data/raw/tetes_de_gondole.csv, data/raw/diffusions_vitrine.csv

Usage : python simulation/generer_donnees_v2.py            (graine fixe : résultat reproductible)
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

try:                                       # suivi MLflow (src/dynproject/suivi.py)
    from dynproject import suivi
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from dynproject import suivi

RACINE = Path(__file__).resolve().parents[1]
ENTREE = RACINE / "data" / "raw" / "v1_original" / "historique_parapharmacie_5ans.csv"
SORTIE = RACINE / "data" / "raw"

# Baisse de la demande, en deux temps (deux demandes successives) :
FACTEUR_DEMANDE = 0.90   # 1) -10 % pour tous les produits, appliqué quand on fabrique la demande
BAISSE_TOTALE = 0.85     # 2) encore -15 % sur le total (200 produits), appliqué ensuite à toute la demande

# Politique de réapprovisionnement, en semaines de demande prévue au-delà du délai fournisseur.
# Calibrée sur la v1 : ~2,4 % de semaines en rupture et ~24 commandes par produit et par an.
SEUIL_COMMANDE = 1.8    # on commande si stock + en-cours < prévision x (délai + 1,8)
NIVEAU_CIBLE = 3.0      # ... de quoi remonter à prévision x (délai + 3,0)

# Les 8 têtes de gondole conservées (identifiants de la v1 gardés pour la traçabilité)
TETES_DE_GONDOLE = [
    ("TG04", "Capillaire"), ("TG06", "Corps & hygiène"), ("TG07", "Hygiène bucco-dentaire"),
    ("TG08", "Minceur"), ("TG10", "Premiers soins"), ("TG11", "Rhume & hiver"),
    ("TG12", "Soins visage"), ("TG13", "Solaire"),
]

# Les 2 diffusions vitrine de la v1 (fichier diffusion.csv), inchangées
DIFFUSIONS_VITRINE = [
    ("DIF0001", "PARA0013", "VIT01", "2026-06-15", 1, "Été 2026 - vague 1"),
    ("DIF0002", "PARA0013", "VIT01", "2026-08-10", 2, "Été 2026 - vague 2"),
]

NOUVEAUX_PRODUITS = {
    "Soins visage": ["Crème riche peaux sèches", "Sérum vitamine C", "Gommage visage", "Crème teintée SPF30",
                     "Lotion tonique", "Baume nuit réparateur", "Crème anti-rougeurs"],
    "Solaire": ["Lait solaire famille SPF50", "Spray solaire enfant SPF50+", "Crème solaire minérale",
                "Gel après-soleil aloe", "Spray solaire peaux sensibles", "Huile bronzante SPF15",
                "Stick solaire enfant", "Autobronzant visage"],
    "Hygiène bucco-dentaire": ["Dentifrice sensibilité", "Brosse à dents électrique", "Bain de bouche fluoré",
                               "Gel gingival", "Recharge hydropulseur", "Dentifrice charbon",
                               "Brossettes coniques", "Spray haleine fraîche"],
    "Rhume & hiver": ["Spray gorge propolis", "Sirop toux grasse", "Pastilles menthe eucalyptus",
                      "Spray nasal décongestionnant", "Gouttes nasales enfant", "Baume respiratoire",
                      "Infusion respiration", "Patchs chauffants"],
    "Compléments alimentaires": ["Vitamine B12", "Ginseng énergie", "Curcuma", "Levure de bière",
                                 "Calcium + D3", "Ashwagandha", "Vitamine D3 gouttes"],
    "Minceur": ["Gélules draineur", "Brûleur ventre plat", "Sachets protéinés", "Crème raffermissante",
                "Thé détox", "Gel cryo jambes", "Gélules satiété", "Huile minceur"],
    "Bébé": ["Crème hydratante bébé", "Shampooing doux bébé", "Mouche-bébé", "Lingettes à l'eau",
             "Crème solaire bébé", "Huile de massage bébé", "Liniment en spray", "Gel lavant 2 en 1"],
    "Capillaire": ["Shampooing kératine", "Sérum fortifiant", "Spray démêlant enfant", "Shampooing sec",
                   "Masque cheveux colorés", "Lotion anti-poux préventive", "Huile capillaire",
                   "Shampooing anti-chute"],
    "Corps & hygiène": ["Crème corps urée", "Gel intime", "Déodorant peau sensible", "Huile de douche",
                        "Crème mains réparatrice", "Pain surgras", "Lait corps atopique"],
    "Premiers soins": ["Pansements hydrocolloïdes", "Sérum physiologique adulte", "Bande élastique",
                       "Crème brûlures", "Spray froid", "Pansements waterproof", "Gants nitrile",
                       "Strips de suture"],
    "Anti-moustiques": ["Lotion répulsive enfant", "Diffuseur anti-moustique", "Spray vêtements",
                        "Lingettes répulsives", "Crème apaisante piqûres", "Bracelet répulsif enfant",
                        "Spray répulsif famille", "Aspi-venin"],
    "Allergies": ["Spray nasal antiallergique", "Collyre antiallergique", "Gélules quercétine",
                  "Baume nasal barrière", "Spray filtre pollen", "Lingettes nasales",
                  "Gouttes oculaires hydratantes", "Crème anti-démangeaisons"],
    "Orthopédie": ["Attelle de genou", "Bas de contention classe 2", "Talonnettes gel", "Collier cervical",
                   "Orthèse cheville", "Coussin lombaire", "Semelles orthopédiques"],
}


# ---------- 1. Ce qu'on apprend de la v1 ----------
def saisonnalite_par_categorie(h: pd.DataFrame) -> dict:
    """Indice saisonnier par catégorie et par semaine ISO (1..53), moyenne 1.

    Pour chaque produit : demande hors promo / sa moyenne annuelle ; on moyenne par catégorie
    et par n° de semaine, puis on lisse sur 5 semaines (en boucle : la semaine 53 touche la semaine 1).
    """
    x = h[h["promo"] == 0].copy()
    x["annee"] = x["semaine"].dt.year
    x["rel"] = x["demande"] / x.groupby(["code_produit", "annee"])["demande"].transform("mean")
    profils = {}
    for cat, g in x.groupby("categorie"):
        idx = g.groupby("num_semaine")["rel"].mean().reindex(range(1, 54)).interpolate().bfill().ffill()
        boucle = pd.concat([idx.iloc[-2:], idx, idx.iloc[:2]])
        lisse = boucle.rolling(5, center=True).mean().iloc[2:-2]
        profils[cat] = (lisse / lisse.mean()).to_numpy()
    return profils


def croissance_annuelle(h: pd.DataFrame) -> float:
    """Croissance moyenne de la demande d'une année pleine à l'autre (≈ +4,5 % en v1)."""
    par_an = h.groupby(h["semaine"].dt.year)["demande"].mean()
    pleines = par_an.iloc[1:-1]  # première et dernière années incomplètes
    return float((pleines.iloc[-1] / pleines.iloc[0]) ** (1 / (len(pleines) - 1)) - 1)


# ---------- 2. Demande ----------
def demande_existants(h: pd.DataFrame, rng) -> pd.DataFrame:
    """-10 % par « amincissement binomial » : chaque client de la v1 est gardé avec une probabilité 0,9.

    Ça garde des entiers, la saisonnalité, les promos et l'aléa propres à chaque produit.
    """
    d = h[["semaine", "code_produit", "promo", "demande"]].copy()
    d["demande"] = rng.binomial(d["demande"].to_numpy(), FACTEUR_DEMANDE)
    return d


def nouveaux_produits(h: pd.DataFrame, rng) -> pd.DataFrame:
    """Attributs des 100 nouveaux produits, tirés dans les distributions observées en v1."""
    v1 = h.groupby("code_produit").first()
    marques = sorted(v1["marque"].unique())
    fournisseurs = sorted(v1["fournisseur"].unique())
    lignes, num = [], 101
    for cat, libelles in NOUVEAUX_PRODUITS.items():
        for lib in libelles:
            pa = round(float(rng.uniform(1.8, 22.0)), 2)
            lignes.append({
                "code_produit": f"PARA{num:04d}", "libelle": lib, "categorie": cat,
                "marque": rng.choice(marques), "fournisseur": rng.choice(fournisseurs),
                "delai_standard_sem": int(rng.integers(1, 4)), "conditionnement": int(rng.choice([6, 12, 24])),
                "prix_achat_ht": pa, "prix_vente_ttc": round(pa * float(rng.uniform(1.62, 2.2)), 2),
            })
            num += 1
    return pd.DataFrame(lignes)


def demande_nouveaux(produits: pd.DataFrame, semaines: pd.DatetimeIndex, profils: dict,
                     croissance: float, niveaux_v1: np.ndarray, rng) -> pd.DataFrame:
    """Demande = niveau x saison(catégorie) x tendance x (x1,77 en promo), tirée selon une loi de Poisson."""
    iso = semaines.isocalendar().week.to_numpy().astype(int)
    annees = (semaines - semaines[0]).days.to_numpy() / 365.25
    n = len(semaines)
    morceaux = []
    for _, p in produits.iterrows():
        niveau = float(rng.choice(niveaux_v1)) * float(rng.uniform(0.8, 1.2)) * FACTEUR_DEMANDE
        base = niveau * profils[p["categorie"]][iso - 1] * (1 + croissance) ** (annees - annees.mean())
        # Épisodes de promo : ~7,5 sur 5 ans comme en v1, 3 % durent 2 semaines
        promo = np.zeros(n, dtype=int)
        for debut in rng.choice(np.arange(2, n - 3), size=int(rng.poisson(7.5)), replace=False):
            promo[debut:debut + (2 if rng.random() < 0.03 else 1)] = 1
        hausse = np.where(promo == 1, rng.lognormal(math.log(1.77), 0.2, n), 1.0)
        morceaux.append(pd.DataFrame({"semaine": semaines, "code_produit": p["code_produit"], "promo": promo,
                                      "demande": rng.poisson(base * hausse)}))
    return pd.concat(morceaux, ignore_index=True)


# ---------- 3. Chaîne de stock ----------
def simuler_stock(demande: np.ndarray, delai: int, cond: int, rng):
    """Simule une semaine après l'autre : réception, vente, puis éventuelle commande.

    Politique de réapprovisionnement « point de commande / niveau cible » : en fin de semaine,
    prévision = moyenne des 4 dernières demandes ; si stock + en-cours < prévision x (délai + SEUIL_COMMANDE),
    on commande de quoi remonter à prévision x (délai + NIVEAU_CIBLE), arrondi au conditionnement supérieur.
    """
    n = len(demande)
    prevision = max(1.0, float(demande[:4].mean()))
    stock = int(round(prevision * 2.5))
    arrivees = {}                       # semaine d'arrivée -> liste d'indices de commandes
    commandes = []                      # (semaine passée, quantité, semaine prévue)
    lignes = []
    for s in range(n):
        recues = arrivees.pop(s, [])
        qte_recue = sum(commandes[c][1] for c in recues)
        stock_debut = stock
        dispo = stock_debut + qte_recue
        vendu = min(int(demande[s]), dispo)
        stock = dispo - vendu
        prevision = float(np.mean(demande[max(0, s - 3):s + 1]))
        en_cours = sum(commandes[c][1] for lst in arrivees.values() for c in lst)
        qte_cmd = 0
        if stock + en_cours < prevision * (delai + SEUIL_COMMANDE):
            besoin = prevision * (delai + NIVEAU_CIBLE) - (stock + en_cours)
            qte_cmd = int(math.ceil(max(besoin, 1) / cond)) * cond
            retard = 0 if rng.random() < 0.94 else int(rng.integers(2, 6))
            commandes.append((s, qte_cmd, s + delai))
            arrivees.setdefault(s + delai + retard, []).append(len(commandes) - 1)
            en_cours += qte_cmd
        lignes.append((stock_debut, qte_cmd, len(commandes) - 1 if qte_cmd else None, recues, qte_recue,
                       int(demande[s]), vendu, int(demande[s]) - vendu, stock, en_cours))
    return lignes, commandes


def construire_historique(produits: pd.DataFrame, demande: pd.DataFrame, semaines: pd.DatetimeIndex, rng):
    """Assemble le CSV au format exact de la v1 (mêmes colonnes, même ordre, même numérotation)."""
    morceaux, n_cmd, n_rec = [], 0, 0
    iso = semaines.isocalendar()
    for _, p in produits.iterrows():
        d = demande[demande["code_produit"] == p["code_produit"]].sort_values("semaine")
        lignes, commandes = simuler_stock(d["demande"].to_numpy(), int(p["delai_standard_sem"]),
                                          int(p["conditionnement"]), rng)
        num_cmd = [f"CMD{n_cmd + i + 1:06d}" for i in range(len(commandes))]
        n_cmd += len(commandes)
        t = pd.DataFrame(lignes, columns=["stock_debut", "qte_commandee", "id_cmd", "recues", "qte_recue",
                                          "demande", "qte_vendue", "ventes_perdues", "stock_fin",
                                          "en_cours_fournisseur"])
        a_commande = t["id_cmd"].notna()
        ids = t["id_cmd"].where(a_commande, 0).astype(int)
        t["num_commande"] = [num_cmd[i] if ok else None for i, ok in zip(ids, a_commande)]
        # semaine prévue = 1re semaine + n° de semaine prévu (les semaines sont régulières, tous les 7 jours)
        t["date_reception_prevue"] = [(semaines[0] + pd.Timedelta(weeks=commandes[i][2])).strftime("%Y-%m-%d")
                                      if ok else None for i, ok in zip(ids, a_commande)]
        num_rec = []
        for r in t["recues"]:
            if r:
                n_rec += 1
                num_rec.append(f"REC{n_rec:06d}")
            else:
                num_rec.append(None)
        t["num_reception"] = num_rec
        t["commandes_receptionnees"] = [";".join(num_cmd[c] for c in r) if r else None for r in t["recues"]]
        t["semaine"] = semaines.strftime("%Y-%m-%d")
        t["annee"] = iso["year"].to_numpy()
        t["num_semaine"] = iso["week"].to_numpy()
        for col in ["code_produit", "libelle", "categorie", "marque", "fournisseur", "delai_standard_sem",
                    "conditionnement", "prix_achat_ht", "prix_vente_ttc"]:
            t[col] = p[col]
        t["promo"] = d["promo"].to_numpy()
        t["rupture"] = (t["ventes_perdues"] > 0).astype(int)
        t["ca_ttc"] = (t["qte_vendue"] * p["prix_vente_ttc"]).round(2)
        t["valeur_stock_ht"] = (t["stock_fin"] * p["prix_achat_ht"]).round(2)
        morceaux.append(t)
    h = pd.concat(morceaux, ignore_index=True)
    colonnes = ["semaine", "annee", "num_semaine", "code_produit", "libelle", "categorie", "marque", "fournisseur",
                "delai_standard_sem", "conditionnement", "prix_achat_ht", "prix_vente_ttc", "promo", "stock_debut",
                "num_commande", "qte_commandee", "date_reception_prevue", "num_reception",
                "commandes_receptionnees", "qte_recue", "demande", "qte_vendue", "ventes_perdues", "stock_fin",
                "en_cours_fournisseur", "rupture", "ca_ttc", "valeur_stock_ht"]
    return h[colonnes]


# ---------- 4. Diffusions ----------
def tg_compact(h: pd.DataFrame) -> str:
    """Chaque épisode de promo d'un produit dont la catégorie a une TG devient une diffusion.

    Format de la v1 : « date:codes », un code par produit, « * » = diffusion de 2 semaines.
    """
    categories_tg = {c for _, c in TETES_DE_GONDOLE}
    x = h[h["categorie"].isin(categories_tg)].sort_values(["code_produit", "semaine"]).copy()
    x["debut_episode"] = (x["promo"] == 1) & (x.groupby("code_produit")["promo"].shift(1, fill_value=0) == 0)
    x["suivante"] = x.groupby("code_produit")["promo"].shift(-1, fill_value=0)
    ep = x[x["debut_episode"]]
    par_date = {}
    for _, r in ep.iterrows():
        code = f"{int(r['code_produit'][4:])}" + ("*" if r["suivante"] == 1 else "")
        par_date.setdefault(r["semaine"], []).append(code)
    return "\n".join(f"{d}:{','.join(codes)}" for d, codes in sorted(par_date.items())) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--graine", type=int, default=2026, help="graine aléatoire (défaut : 2026)")
    args = parser.parse_args()
    with suivi.execution("generer_donnees_v2", graine=args.graine, facteur_demande=FACTEUR_DEMANDE,
                         baisse_totale=BAISSE_TOTALE, seuil_commande=SEUIL_COMMANDE,
                         niveau_cible=NIVEAU_CIBLE, entree=ENTREE) as s:
        generer(args, s)


def generer(args, s: suivi.Suivi) -> None:
    rng = np.random.default_rng(args.graine)

    h1 = pd.read_csv(ENTREE, sep=";", decimal=",")
    h1["semaine"] = pd.to_datetime(h1["semaine"])
    semaines = pd.DatetimeIndex(sorted(h1["semaine"].unique()))

    # Produits : les 100 de la v1 + 100 nouveaux
    attributs = ["code_produit", "libelle", "categorie", "marque", "fournisseur", "delai_standard_sem",
                 "conditionnement", "prix_achat_ht", "prix_vente_ttc"]
    produits_v1 = h1.groupby("code_produit")[attributs[1:]].first().reset_index()
    produits_v2 = nouveaux_produits(h1, rng)
    produits = pd.concat([produits_v1, produits_v2], ignore_index=True)

    # Demande
    profils = saisonnalite_par_categorie(h1)
    croissance = croissance_annuelle(h1)
    niveaux_v1 = h1.groupby("code_produit")["demande"].mean().to_numpy()
    demande = pd.concat([demande_existants(h1, rng),
                         demande_nouveaux(produits_v2, semaines, profils, croissance, niveaux_v1, rng)],
                        ignore_index=True)
    # Encore -15 % sur le total : nouvel amincissement binomial de toute la demande. Il a son propre
    # générateur aléatoire, pour que tout ce qui précède reste identique à la version à -10 %.
    rng_baisse = np.random.default_rng(args.graine + 1)
    demande["demande"] = rng_baisse.binomial(demande["demande"].to_numpy(), BAISSE_TOTALE)

    # Stock, commandes, réceptions
    h2 = construire_historique(produits, demande, semaines, rng)
    h2.to_csv(SORTIE / "historique_parapharmacie_5ans_v2.csv", sep=";", decimal=",", index=False)
    (SORTIE / "tg_compact_v2.txt").write_text(tg_compact(h2), encoding="utf-8")
    pd.DataFrame(TETES_DE_GONDOLE, columns=["id_emplacement", "categorie"]).to_csv(
        SORTIE / "tetes_de_gondole.csv", sep=";", index=False)
    pd.DataFrame(DIFFUSIONS_VITRINE, columns=["id_diffusion", "code_produit", "id_emplacement", "date_debut",
                                              "nb_semaines", "campagne"]).to_csv(
        SORTIE / "diffusions_vitrine.csv", sep=";", index=False)

    # Résumé
    print(f"Croissance annuelle reprise de la v1 : {croissance:+.1%}")
    print(f"Produits : {h2['code_produit'].nunique()} · lignes : {len(h2):,}")
    for nom, h in [("v1", h1), ("v2, 100 produits d'origine", h2[h2["code_produit"] <= "PARA0100"]), ("v2 total", h2)]:
        print(f"  {nom:28} ventes {h['qte_vendue'].sum():>9,} · CA {h['ca_ttc'].sum():>12,.0f} € · "
              f"ruptures {h['rupture'].mean():.1%} · commandes/produit/an "
              f"{h['num_commande'].notna().sum() / h['code_produit'].nunique() / 5:.1f}")
    print(f"Diffusions TG : {sum(len(l.split(':')[1].split(',')) for l in tg_compact(h2).split())} "
          f"sur {len(TETES_DE_GONDOLE)} TG")
    print(f"Fichiers écrits dans {SORTIE}")

    s.mesures({"croissance_annuelle": croissance, "produits": h2["code_produit"].nunique(), "lignes": len(h2),
               "nb_tetes_de_gondole": len(TETES_DE_GONDOLE)})
    for nom, h in [("v1", h1), ("v2", h2)]:
        s.mesures({"ventes": h["qte_vendue"].sum(), "ca_ttc": h["ca_ttc"].sum(), "taux_rupture": h["rupture"].mean(),
                   "commandes_par_produit_an": h["num_commande"].notna().sum() / h["code_produit"].nunique() / 5},
                  prefixe=f"{nom}/")
    for nom in ("tg_compact_v2.txt", "tetes_de_gondole.csv", "diffusions_vitrine.csv"):
        s.fichier(SORTIE / nom, "donnees")


if __name__ == "__main__":
    main()
