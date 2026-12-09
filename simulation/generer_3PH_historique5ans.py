"""Génère le jeu de données brut 3PH_historique5ans : 3 pharmacies, 5 ans (15/11/2021 -> 14/11/2026).

Sources produites (format français : séparateur « ; », décimale « , », UTF-8), comme les exports
d'un logiciel de gestion officinale :

  référentiel   pharmacies, fournisseurs, produits (200), tarifs (historisés, par pharmacie),
                assortiment (150 produits par pharmacie), tetes_de_gondole (10 par pharmacie)
  marketing     diffusions_tg : quel produit sur quelle tête de gondole, quelles semaines
  ventes        ventes (tickets de caisse) + lignes_vente ; manquants (demandes non servies, rupture)
  stock         stock_initial ; commandes + lignes_commande ; receptions + lignes_reception

  PH01 Pharmacie du Centre    standard : centre-ville, gros volume
  PH02 Pharmacie des Tilleuls standard : péri-urbaine, ~55 % du volume de PH01, mix différent
  PH03 Pharmacie Test         DÉTERMINISTE : chiffres ronds et réguliers à tous les niveaux

Les ventes des têtes de gondole sont incluses dans les ventes, sans aucun marquage :
seule diffusions_tg dit quel produit était exposé (l'effet doit être retrouvé par l'analyse).

Simulation au JOUR (du lundi au samedi) : livraisons le lundi matin, ventes chaque jour dans la limite
du stock (sinon : manquant), commande fournisseur le samedi soir.

Entrée  : historique_parapharmacie_5ans_v2.csv (catalogue, saisonnalité et niveaux de demande)
Usage   : python simulation/generer_3PH_historique5ans.py   (graine fixe : résultat identique à chaque fois)
          python simulation/generer_3PH_historique5ans.py <historique_v2.csv> <dossier_sortie>
"""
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
SRC = sys.argv[1] if len(sys.argv) > 1 else RACINE / "data" / "raw" / "v1.5" / "historique_parapharmacie_5ans_v2.csv"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else RACINE / "data" / "raw" / "3PH_historique5ans"
OUT.mkdir(parents=True, exist_ok=True)
GRAINE = 2026
rng = np.random.default_rng(GRAINE)
# Exécution MLflow ouverte jusqu'à la fin du script (close en FAILED si le script s'arrête sur une erreur)
SUIVI = suivi.demarrer("generer_3PH_historique5ans", source=SRC, sortie=OUT, graine=GRAINE)

# ============================ CALENDRIER & CATALOGUE ============================
v2 = pd.read_csv(SRC, sep=";", decimal=",")
v2["semaine"] = pd.to_datetime(v2["semaine"])
SEMAINES = pd.DatetimeIndex(sorted(v2["semaine"].unique()))          # 261 lundis
NW = len(SEMAINES)
JOURS = pd.DatetimeIndex([s + pd.Timedelta(days=j) for s in SEMAINES for j in range(6)])
ISO = SEMAINES.isocalendar().week.to_numpy().astype(int)
ANS = (SEMAINES - SEMAINES[0]).days.to_numpy() / 365.25

cat = (v2.drop_duplicates("code_produit")
       [["code_produit", "libelle", "categorie", "marque", "fournisseur", "delai_standard_sem",
         "conditionnement", "prix_achat_ht", "prix_vente_ttc"]]
       .rename(columns={"fournisseur": "code_fournisseur"}).sort_values("code_produit").reset_index(drop=True))
cat["taux_tva"] = np.where(cat["categorie"] == "Compléments alimentaires", 5.5, 20.0)
P = {c: i for i, c in enumerate(cat["code_produit"])}

# saisonnalité par catégorie (indice par semaine ISO, moyenne 1) et niveau de base par produit, appris sur v2
x = v2[v2["promo"] == 0].copy()
x["an"] = x["semaine"].dt.year
x["rel"] = x["demande"] / x.groupby(["code_produit", "an"])["demande"].transform("mean")
SAISON = {}
for c, g in x.groupby("categorie"):
    idx = g.groupby("num_semaine")["rel"].mean().reindex(range(1, 54)).interpolate().bfill().ffill()
    b = pd.concat([idx.iloc[-2:], idx, idx.iloc[:2]]).rolling(5, center=True).mean().iloc[2:-2]
    SAISON[c] = (b / b.mean()).to_numpy()
BASE = x.groupby("code_produit")["demande"].mean()

POIDS_JOUR = np.array([0.15, 0.16, 0.17, 0.16, 0.17, 0.19])           # lundi .. samedi
REVISIONS = pd.to_datetime(["2021-11-15", "2022-01-03", "2023-01-02", "2024-01-01", "2025-01-06", "2026-01-05"])
INFLATION = [1.00, 1.02, 1.04, 1.03, 1.02, 1.015]

TG_IDS = {"Allergies": "TG01", "Anti-moustiques": "TG02", "Bébé": "TG03", "Capillaire": "TG04",
          "Compléments alimentaires": "TG05", "Corps & hygiène": "TG06", "Hygiène bucco-dentaire": "TG07",
          "Minceur": "TG08", "Orthopédie": "TG09", "Premiers soins": "TG10", "Rhume & hiver": "TG11",
          "Soins visage": "TG12", "Solaire": "TG13"}
TG_8_V2 = ["Capillaire", "Corps & hygiène", "Hygiène bucco-dentaire", "Minceur", "Premiers soins",
           "Rhume & hiver", "Soins visage", "Solaire"]

PHARMACIES = pd.DataFrame([
    dict(code_pharmacie="PH01", nom="Pharmacie du Centre", type="standard", adresse="12 place de la République",
         code_postal="69002", ville="Lyon", nb_caisses=3),
    dict(code_pharmacie="PH02", nom="Pharmacie des Tilleuls", type="standard", adresse="4 allée des Tilleuls",
         code_postal="69500", ville="Bron", nb_caisses=2),
    dict(code_pharmacie="PH03", nom="Pharmacie Test", type="controle", adresse="1 rue du Contrôle",
         code_postal="69000", ville="Lyon", nb_caisses=1),
])
TG_PAR_PHARMA = {
    "PH01": TG_8_V2 + ["Bébé", "Compléments alimentaires"],
    "PH02": [c for c in TG_8_V2 if c != "Minceur"] + ["Bébé", "Compléments alimentaires", "Orthopédie"],
    "PH03": TG_8_V2 + ["Bébé", "Compléments alimentaires"],
}
STD = {
    "PH01": dict(echelle=0.23, croissance=0.045, mix_sd=0.15, bruit=0.12, p_retard=0.05,
                 poids_cat={"Orthopédie": 0.35, "Bébé": 0.8, "Allergies": 0.8}),
    "PH02": dict(echelle=0.13, croissance=0.025, mix_sd=0.25, bruit=0.16, p_retard=0.07,
                 poids_cat={"Minceur": 0.35, "Solaire": 0.7, "Anti-moustiques": 0.7}),
}
SEUIL, CIBLE = 1.5, 3.0          # réappro : commande si stock+en-cours < prévision x (délai+1,5) ; jusqu'à (délai+3)
SUIVI.parametres(seuil_commande=SEUIL, niveau_cible=CIBLE)
SUIVI.dictionnaire({"STD": STD, "TG_PAR_PHARMA": TG_PAR_PHARMA}, "parametres_pharmacies.json")


def save(df, nom):
    df.to_csv(OUT / f"{nom}.csv", sep=";", decimal=",", index=False, encoding="utf-8")
    print(f"  {nom + '.csv':24s} {len(df):>10,} lignes")
    SUIVI.mesures({nom: len(df)}, prefixe="lignes/")
    if len(df) <= 5_000:                   # petits fichiers (référentiel, diffusions) : copiés dans MLflow
        SUIVI.fichier(OUT / f"{nom}.csv", "donnees")


def prix_rond(p):
    return round(round(p, 1) - 0.01, 2)


# ================================ RÉFÉRENTIEL =================================
fournisseurs = pd.DataFrame({
    "code_fournisseur": [f"FRN0{i}" for i in range(1, 9)],
    "raison_sociale": ["Répartition Pharma Sud", "DistriSanté", "Parapharm Logistique", "MedLog Distribution",
                       "Officina Supply", "Groupe Rhône Répartition", "SantéDirect Grossiste",
                       "Alpes Pharma Distribution"],
    "jour_livraison": "lundi"})
produits = cat.rename(columns={"prix_achat_ht": "prix_achat_ht_catalogue",
                               "prix_vente_ttc": "prix_public_conseille_ttc"})


def ean13(i):
    s = f"20{i:010d}"
    return s + str((10 - sum(int(d) * (3 if k % 2 else 1) for k, d in enumerate(s)) % 10) % 10)


produits.insert(1, "ean13", [ean13(i + 1) for i in range(len(produits))])

# --- assortiments : 150 produits sur 200 par pharmacie ---
assort = {"PH03": list(cat["code_produit"][:150])}            # PH03 : PARA0001 à PARA0150
for ph, prm in STD.items():
    w = cat["categorie"].map(prm["poids_cat"]).fillna(1.0).to_numpy() * rng.uniform(0.5, 1.5, len(cat))
    choisis = set()
    for c in TG_PAR_PHARMA[ph]:                               # au moins 8 produits par catégorie avec TG
        dans = cat.index[cat["categorie"] == c].to_numpy()
        choisis |= set(rng.choice(dans, 8, replace=False, p=w[dans] / w[dans].sum()))
    reste = np.array([i for i in range(len(cat)) if i not in choisis])
    choisis |= set(rng.choice(reste, 150 - len(choisis), replace=False, p=w[reste] / w[reste].sum()))
    assort[ph] = sorted(cat["code_produit"][sorted(choisis)])
assortiment = pd.DataFrame([dict(code_pharmacie=ph, code_produit=c, date_referencement="2021-11-15")
                            for ph in ["PH01", "PH02", "PH03"] for c in assort[ph]])

tetes = pd.DataFrame([dict(code_pharmacie=ph, id_emplacement=TG_IDS[c], categorie=c, libelle=f"TG {c}")
                      for ph in ["PH01", "PH02", "PH03"] for c in sorted(TG_PAR_PHARMA[ph], key=TG_IDS.get)])

# --- tarifs : PH01 = catalogue puis révisions annuelles ; PH02 ~3 % moins cher ; PH03 10 € puis 11 € ---
TA = {ph: np.zeros((len(cat), len(REVISIONS))) for ph in ["PH01", "PH02"]}
TV = {ph: np.zeros((len(cat), len(REVISIONS))) for ph in ["PH01", "PH02"]}
tarifs = []
for i, p in cat.iterrows():
    pa, pv = p["prix_achat_ht"], p["prix_vente_ttc"]
    for k in range(len(REVISIONS)):
        if k:
            f = INFLATION[k] * rng.normal(1, 0.008)
            pa, pv = round(pa * f, 2), pv * f
        fin = (REVISIONS[k + 1] - pd.Timedelta(days=1)).strftime("%Y-%m-%d") if k + 1 < len(REVISIONS) else ""
        for ph, coef in [("PH01", 1.0), ("PH02", 0.97)]:
            v = p["prix_vente_ttc"] if (k == 0 and ph == "PH01") else prix_rond(pv * coef)
            TA[ph][i, k], TV[ph][i, k] = pa, v
            if p["code_produit"] in assort[ph]:
                tarifs.append(dict(code_pharmacie=ph, code_produit=p["code_produit"],
                                   date_debut=REVISIONS[k].strftime("%Y-%m-%d"), date_fin=fin,
                                   prix_achat_ht=pa, prix_vente_ttc=v))
HAUSSE_PH03 = pd.Timestamp("2025-01-01")
for c in assort["PH03"]:
    tarifs += [dict(code_pharmacie="PH03", code_produit=c, date_debut="2021-11-15", date_fin="2024-12-31",
                    prix_achat_ht=5.0, prix_vente_ttc=10.0),
               dict(code_pharmacie="PH03", code_produit=c, date_debut="2025-01-01", date_fin="",
                    prix_achat_ht=5.5, prix_vente_ttc=11.0)]
tarifs = pd.DataFrame(tarifs)


def k_tarif(dates):
    return np.searchsorted(REVISIONS.values, np.asarray(dates, dtype="datetime64[ns]"), side="right") - 1


def prix(ph, i_prod, dates):
    """(prix_achat_ht, prix_vente_ttc) en vigueur, vectorisé sur des dates."""
    dates = pd.DatetimeIndex(np.atleast_1d(dates))
    if ph == "PH03":
        apres = dates >= HAUSSE_PH03
        return np.where(apres, 5.5, 5.0), np.where(apres, 11.0, 10.0)
    k = k_tarif(dates)
    return TA[ph][i_prod, k], TV[ph][i_prod, k]


# ================================ DIFFUSIONS TG ===============================
def diffusions_standard(ph):
    """Chaque TG : ~1 semaine sur 2 occupée, diffusions de 1 ou 2 semaines, 1 ou 2 produits de la catégorie."""
    lignes = []
    for c in TG_PAR_PHARMA[ph]:
        prods = [p for p in assort[ph] if cat.at[P[p], "categorie"] == c]
        dernier = {p: -99 for p in prods}
        w = 0
        while w < NW - 1:
            if rng.random() < 0.55:
                duree = 2 if rng.random() < 0.3 else 1
                n = 2 if (rng.random() < 0.25 and len(prods) > 3) else 1
                libres = [p for p in prods if w - dernier[p] > 8]
                if len(libres) < n:
                    libres = prods
                for p in rng.choice(libres, n, replace=False):
                    hausse = float(rng.lognormal(math.log(1.45), 0.15))
                    lignes.append(dict(code_pharmacie=ph, id_emplacement=TG_IDS[c], code_produit=p,
                                       semaine_debut=w, nb_semaines=duree, hausse=hausse))
                    dernier[p] = w
                w += duree
            else:
                w += 1
    return lignes


def diffusions_ph03():
    """PH03 : chaque TG diffuse 1 produit pendant la 1re semaine de chaque mois (lundi entre le 1er et le 7),
    en faisant tourner les produits de la catégorie dans l'ordre des codes. Effet : demande x2 exactement."""
    lignes = []
    premieres = [w for w, s in enumerate(SEMAINES) if s.day <= 7]
    for c in TG_PAR_PHARMA["PH03"]:
        prods = [p for p in assort["PH03"] if cat.at[P[p], "categorie"] == c]
        for k, w in enumerate(premieres):
            lignes.append(dict(code_pharmacie="PH03", id_emplacement=TG_IDS[c], code_produit=prods[k % len(prods)],
                               semaine_debut=w, nb_semaines=1, hausse=2.0))
    return lignes


diff = pd.DataFrame(diffusions_standard("PH01") + diffusions_standard("PH02") + diffusions_ph03())


# ============================ SIMULATION DU STOCK =============================
def simuler(ph, code, demande_jour, retards, politique, stock0):
    """demande_jour : (NW, 6). retards : {semaine_commande: semaines de retard}.
    Rend ventes (NW,6), manquants (NW,6), liste des commandes [(sem_cmd, qte, sem_prevue, sem_reelle|None)]."""
    L = int(cat.at[P[code], "delai_standard_sem"])
    vendu = np.zeros_like(demande_jour)
    perdu = np.zeros_like(demande_jour)
    arrivees, cmds = {}, []
    stock, en_cours = stock0, 0
    for w in range(NW):
        for ic in arrivees.pop(w, []):
            stock += cmds[ic][1]
            en_cours -= cmds[ic][1]
        for j in range(6):
            v = min(demande_jour[w, j], stock)
            vendu[w, j], perdu[w, j] = v, demande_jour[w, j] - v
            stock -= v
        q = politique(w, stock, en_cours, vendu, perdu, L)
        if q > 0:
            reelle = w + L + retards.get(w, 0)
            cmds.append((w, q, w + L, reelle if reelle < NW else None))
            if reelle < NW:
                arrivees.setdefault(reelle, []).append(len(cmds) - 1)
            en_cours += q
    return vendu, perdu, cmds


resultats = {}      # ph -> dict(code -> (vendu, perdu, cmds, stock0))
for ph, prm in STD.items():
    print(f"simulation {ph}")
    d_ph = diff[diff["code_pharmacie"] == ph]
    hausse_tg = {}
    for r in d_ph.itertuples():
        for k in range(r.nb_semaines):
            if r.semaine_debut + k < NW:
                hausse_tg[(r.code_produit, r.semaine_debut + k)] = r.hausse
    res = {}
    for code in assort[ph]:
        i = P[code]
        c, L, cond = cat.at[i, "categorie"], int(cat.at[i, "delai_standard_sem"]), int(cat.at[i, "conditionnement"])
        mix = rng.lognormal(0, prm["mix_sd"])
        lam = BASE[code] * prm["echelle"] * mix * SAISON[c][ISO - 1] * (1 + prm["croissance"]) ** ANS
        lam = lam * np.array([hausse_tg.get((code, w), 1.0) for w in range(NW)])
        lam = lam * rng.lognormal(-prm["bruit"] ** 2 / 2, prm["bruit"], NW)
        dem = rng.poisson(lam[:, None] * POIDS_JOUR[None, :])
        retards = {w: int(rng.integers(1, 4)) for w in range(NW) if rng.random() < prm["p_retard"]}
        prev0 = lam[:4].mean()

        def politique(w, stock, en_cours, vendu, perdu, L, cond=cond, prev0=prev0):
            h = (vendu[max(0, w - 3):w + 1] + perdu[max(0, w - 3):w + 1]).sum(axis=1)
            f = max(h.mean() if w >= 3 else prev0, 0.5)
            if stock + en_cours < f * (L + SEUIL):
                return int(math.ceil((f * (L + CIBLE) - stock - en_cours) / cond) * cond)
            return 0
        stock0 = int(round(prev0 * (L + 2)))
        res[code] = simuler(ph, code, dem, retards, politique, stock0) + (stock0,)
    resultats[ph] = res

# --- PH03 : 4 unités / produit / jour (24 / semaine = 1, 2 ou 4 colis), x2 en semaine TG,
#     commande du samedi = quantité vendue de la semaine, livrée exactement au délai standard. ---
print("simulation PH03")
PROD_RUPTURE = [p for p in assort["PH03"] if cat.at[P[p], "categorie"] == "Orthopédie"][0]
W_RET = [int(np.where(SEMAINES == pd.Timestamp(d))[0][0]) for d in ["2025-03-17", "2025-03-24"]]   # livraisons prévues
W_LIV = int(np.where(SEMAINES == pd.Timestamp("2025-03-31"))[0][0])                                # livrées ensemble
d3 = diff[diff["code_pharmacie"] == "PH03"]
tg3 = {(r.code_produit, r.semaine_debut) for r in d3.itertuples()}
res = {}
for code in assort["PH03"]:
    L = int(cat.at[P[code], "delai_standard_sem"])
    dem = np.full((NW, 6), 4)
    for w in range(NW):
        if (code, w) in tg3:
            dem[w, :] = 8
    retards = {wp - L: W_LIV - wp for wp in W_RET} if code == PROD_RUPTURE else {}
    res[code] = simuler("PH03", code, dem, retards,
                        lambda w, s, e, vendu, perdu, L: int(vendu[w].sum()), 24 * (L + 1)) + (24 * (L + 1),)
resultats["PH03"] = res

# ============================== TABLES DE SORTIE ==============================
print("\nconstruction des tables")
id_vente = id_ligne = id_cmd = id_lcmd = id_rec = id_lrec = 0
V, LV, MQ, CMD, LCMD, REC, LREC, S0 = [], [], [], [], [], [], [], []
LETTRES = list("ABCDEFGHJKMNPRSTUVWXYZ")


def heures_std(n, samedi):
    comp = rng.choice(3, n, p=[0.45, 0.15, 0.40])
    m = rng.normal(np.array([645, 810, 1050])[comp], np.array([75, 60, 70])[comp])
    fin = 1140 if samedi else 1170
    hors = (m < 510) | (m >= fin)
    m[hors] = rng.uniform(510, fin - 1, hors.sum())
    return np.sort(np.floor(m) * 60 + rng.integers(0, 60, n))


for ph in ["PH01", "PH02", "PH03"]:
    res = resultats[ph]
    codes = assort[ph]
    ip = np.array([P[c] for c in codes])
    nb_caisses = int(PHARMACIES.set_index("code_pharmacie").at[ph, "nb_caisses"])
    ventes_j = np.stack([res[c][0] for c in codes])          # (n_prod, NW, 6)
    perdu_j = np.stack([res[c][1] for c in codes])
    tva = cat["taux_tva"].to_numpy()

    # ---------- stock initial et manquants ----------
    S0.append(pd.DataFrame({"code_pharmacie": ph, "date_inventaire": "2021-11-14", "code_produit": codes,
                            "quantite": [res[c][3] for c in codes]}))
    pi, wi, ji = np.nonzero(perdu_j)
    MQ.append(pd.DataFrame({"code_pharmacie": ph,
                            "date": (SEMAINES[wi] + pd.to_timedelta(ji, "D")).strftime("%Y-%m-%d"),
                            "code_produit": np.array(codes)[pi], "quantite_non_servie": perdu_j[pi, wi, ji]}))

    # ---------- tickets ----------
    for w in range(NW):
        for j in range(6):
            jour = SEMAINES[w] + pd.Timedelta(days=j)
            q = ventes_j[:, w, j]
            if ph == "PH03":
                # paire n (produits 2n-1, 2n de l'assortiment) -> 2 tickets / jour, quantité = ventes du jour / 2
                lp, lq, lt = [], [], []
                for n in range(len(codes) // 2):
                    for t in range(2):
                        for a in (2 * n, 2 * n + 1):
                            if q[a] > 0:
                                lp.append(a)
                                lq.append(q[a] // 2)
                                lt.append(2 * n + t)
                lig = pd.DataFrame({"t": lt, "p": lp, "q": lq})
                nums = np.sort(lig["t"].unique())
                sec = 9 * 3600 + nums * 240                       # un ticket toutes les 4 min à partir de 9h00
                remap = {t: k for k, t in enumerate(nums)}
                lig["t"] = lig["t"].map(remap)
                nt = len(nums)
                caisse, op, pay = np.ones(nt, int), np.full(nt, "OP01"), np.full(nt, "CB")
            else:
                pp, pq = [], []
                for a in np.nonzero(q)[0]:
                    r = q[a]
                    while r > 0:
                        k = min(r, rng.choice([1, 2, 3], p=[0.82, 0.14, 0.04]))
                        pp.append(a)
                        pq.append(k)
                        r -= k
                if not pp:
                    continue
                perm = rng.permutation(len(pp))
                pp, pq = np.array(pp)[perm], np.array(pq)[perm]
                taille = rng.geometric(0.6, len(pp))
                t = np.repeat(np.arange(len(taille)), taille)[:len(pp)]
                lig = pd.DataFrame({"t": t, "p": pp, "q": pq}).groupby(["t", "p"], as_index=False)["q"].sum()
                nt = int(lig["t"].max()) + 1
                sec = heures_std(nt, j == 5)
                caisse = rng.integers(1, nb_caisses + 1, nt)
                op = rng.choice([f"OP{i:02d}" for i in range(1, 3 * nb_caisses + 1)], nt)
                pay = rng.choice(["CB", "ESPECES", "CHEQUE"], nt, p=[0.78, 0.19, 0.03])
            ids = id_vente + 1 + np.arange(nt)
            V.append(pd.DataFrame({"id_vente": ids, "code_pharmacie": ph,
                                   "date_heure": (jour + pd.to_timedelta(sec, "s")).strftime("%Y-%m-%d %H:%M:%S"),
                                   "num_caisse": caisse, "code_operateur": op, "mode_paiement": pay}))
            pa, pv = prix(ph, ip[lig["p"].to_numpy()], np.repeat(jour, len(lig)))
            mt = np.round(lig["q"].to_numpy() * pv, 2)
            tx = tva[ip[lig["p"].to_numpy()]]
            LV.append(pd.DataFrame({"id_vente": ids[lig["t"].to_numpy()], "code_pharmacie": ph,
                                    "code_produit": np.array(codes)[lig["p"].to_numpy()],
                                    "quantite": lig["q"].to_numpy(), "prix_unitaire_ttc": pv,
                                    "montant_ttc": mt, "taux_tva": tx, "montant_ht": np.round(mt / (1 + tx / 100), 2)}))
            id_vente += nt

    # ---------- commandes et réceptions ----------
    lc = []
    for c in codes:
        for (w, q, wp, wr) in res[c][2]:
            lc.append(dict(code_produit=c, sem_cmd=w, qte=q, sem_prevue=wp, sem_reelle=wr))
    lc = pd.DataFrame(lc)
    lc["code_fournisseur"] = lc["code_produit"].map(cat.set_index("code_produit")["code_fournisseur"])
    lc = lc.sort_values(["sem_cmd", "code_fournisseur", "code_produit"]).reset_index(drop=True)
    lc["date_commande"] = SEMAINES[lc["sem_cmd"]] + pd.Timedelta(days=5)          # samedi
    entete = lc.groupby(["sem_cmd", "code_fournisseur"], sort=False).ngroup()
    lc["num_commande"] = [f"C{id_cmd + 1 + k:07d}" for k in entete]
    id_cmd += entete.max() + 1
    lc["id_ligne_commande"] = id_lcmd + 1 + np.arange(len(lc))
    id_lcmd += len(lc)
    lc["prix_achat_ht"] = prix(ph, lc["code_produit"].map(P).to_numpy(), lc["date_commande"])[0]
    lc["montant_ht"] = (lc["qte"] * lc["prix_achat_ht"]).round(2)
    lc["date_livraison_prevue"] = [SEMAINES[0] + pd.Timedelta(weeks=int(w)) for w in lc["sem_prevue"]]
    statut = lc.groupby("num_commande")["sem_reelle"].agg(
        lambda s: "SOLDEE" if s.notna().all() else ("EN_ATTENTE" if s.isna().all() else "PARTIELLE"))
    entetes = lc.groupby("num_commande", sort=False).agg(
        code_fournisseur=("code_fournisseur", "first"), date_commande=("date_commande", "first"),
        nb_lignes=("id_ligne_commande", "size"), montant_ht=("montant_ht", "sum")).reset_index()
    entetes["code_pharmacie"] = ph
    entetes["statut"] = entetes["num_commande"].map(statut)
    entetes["montant_ht"] = entetes["montant_ht"].round(2)
    CMD.append(entetes)
    LCMD.append(lc.assign(code_pharmacie=ph)[["id_ligne_commande", "num_commande", "code_pharmacie", "code_produit",
                                              "qte", "prix_achat_ht", "montant_ht", "date_livraison_prevue"]]
                .rename(columns={"qte": "quantite_commandee"}))

    rc = lc[lc["sem_reelle"].notna()].copy()
    rc["sem_reelle"] = rc["sem_reelle"].astype(int)
    rc = rc.sort_values(["sem_reelle", "code_fournisseur", "id_ligne_commande"])
    rc["date_reception"] = SEMAINES[rc["sem_reelle"]]
    ent = rc.groupby(["sem_reelle", "code_fournisseur"], sort=False).ngroup()
    rc["num_reception"] = [f"R{id_rec + 1 + k:07d}" for k in ent]
    id_rec += ent.max() + 1
    rc["id_ligne_reception"] = id_lrec + 1 + np.arange(len(rc))
    id_lrec += len(rc)
    if ph == "PH03":
        rc["num_lot"] = [f"LOT{d:%Y%m%d}" for d in rc["date_reception"]]
        rc["date_peremption"] = rc["date_reception"] + pd.DateOffset(years=2)
    else:
        rc["num_lot"] = [f"L{rng.integers(10, 99)}{''.join(rng.choice(LETTRES, 2))}{rng.integers(1000, 9999)}"
                         for _ in range(len(rc))]
        rc["date_peremption"] = rc["date_reception"] + pd.to_timedelta(rng.integers(365, 3 * 365, len(rc)), "D")
    REC.append(rc.groupby("num_reception", sort=False).agg(
        code_fournisseur=("code_fournisseur", "first"), date_reception=("date_reception", "first"),
        nb_lignes=("id_ligne_reception", "size"), montant_ht=("montant_ht", "sum")).reset_index()
        .assign(code_pharmacie=ph, montant_ht=lambda d: d["montant_ht"].round(2)))
    LREC.append(rc.assign(code_pharmacie=ph)[["id_ligne_reception", "num_reception", "code_pharmacie",
                                              "id_ligne_commande", "code_produit", "qte", "prix_achat_ht",
                                              "num_lot", "date_peremption"]].rename(columns={"qte": "quantite_recue"}))

ventes = pd.concat(V, ignore_index=True)
lignes_vente = pd.concat(LV, ignore_index=True)
lignes_vente.insert(0, "id_ligne_vente", np.arange(1, len(lignes_vente) + 1))
lignes_vente.insert(2, "num_ligne", lignes_vente.groupby("id_vente").cumcount() + 1)
tot = lignes_vente.groupby("id_vente").agg(nb_articles=("quantite", "sum"), montant_ttc=("montant_ttc", "sum"))
ventes = ventes.join(tot.round(2), on="id_vente")

commandes = pd.concat(CMD, ignore_index=True)[["num_commande", "code_pharmacie", "code_fournisseur", "date_commande",
                                                "nb_lignes", "montant_ht", "statut"]]
receptions = pd.concat(REC, ignore_index=True)
receptions["num_bl"] = [f"BL{f[-2:]}{d:%y%m%d}{i % 1000:03d}" for i, (f, d) in
                        enumerate(zip(receptions["code_fournisseur"], receptions["date_reception"]))]
receptions = receptions[["num_reception", "code_pharmacie", "code_fournisseur", "date_reception", "num_bl",
                         "nb_lignes", "montant_ht"]]

diffusions_tg = diff.assign(
    date_debut=SEMAINES[diff["semaine_debut"]].strftime("%Y-%m-%d"),
    categorie=diff["id_emplacement"].map({v: k for k, v in TG_IDS.items()}))
diffusions_tg = diffusions_tg.sort_values(["code_pharmacie", "date_debut", "id_emplacement", "code_produit"])
diffusions_tg["id_diffusion"] = [f"D{i:05d}" for i in range(1, len(diffusions_tg) + 1)]
iso = pd.to_datetime(diffusions_tg["date_debut"]).dt.isocalendar()
diffusions_tg["campagne"] = (diffusions_tg["categorie"] + " - " + iso["year"].astype(str) + "-S"
                             + iso["week"].astype(int).map("{:02d}".format))
diffusions_tg = diffusions_tg[["id_diffusion", "code_pharmacie", "id_emplacement", "code_produit", "date_debut",
                               "nb_semaines", "campagne"]]

print("\nécriture", OUT)
save(PHARMACIES, "pharmacies")
save(fournisseurs, "fournisseurs")
save(produits, "produits")
save(tarifs, "tarifs")
save(assortiment, "assortiment")
save(tetes, "tetes_de_gondole")
save(diffusions_tg, "diffusions_tg")
save(pd.concat(S0, ignore_index=True), "stock_initial")
save(ventes, "ventes")
save(lignes_vente, "lignes_vente")
save(pd.concat(MQ, ignore_index=True), "manquants")
save(commandes, "commandes")
save(pd.concat(LCMD, ignore_index=True), "lignes_commande")
save(receptions, "receptions")
save(pd.concat(LREC, ignore_index=True), "lignes_reception")
print("Produit en rupture contrôlée PH03 :", PROD_RUPTURE)
SUIVI.tags(produit_rupture_ph03=PROD_RUPTURE)
for ph, g in ventes.groupby("code_pharmacie"):
    SUIVI.mesures({"tickets": len(g), "ca_ttc": g["montant_ttc"].sum(), "articles": g["nb_articles"].sum()},
                  prefixe=f"{ph}/")
SUIVI.terminer()
