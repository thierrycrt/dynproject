"""
risque_rupture.py
=================
Calcule, pour chaque produit, la probabilité de tomber en rupture de stock
dans les 15, 30 et 60 prochains jours, puis produit les compteurs pour les
tuiles de la page d'accueil.

Méthode (simulation de Monte-Carlo) :
  1. Prévision de la demande hebdomadaire = niveau récent x saisonnalité.
  2. Incertitude de la demande = écart-type des erreurs passées du modèle.
  3. Approvisionnement = commandes fournisseur ouvertes + futures commandes
     selon la règle habituelle (en semaines de couverture), avec un
     retard et un risque de non-livraison tirés de l'historique fournisseur.
  4. On simule N scénarios jour par jour ; la probabilité de rupture à H jours
     est la part des scénarios où le stock atteint 0 avant H jours.

Deux scénarios sont calculés :
  - proba_rupture_XXj        : en continuant la politique de commande habituelle
                               (déduite de l'historique) -> utilisé pour les tuiles
  - proba_sans_commande_XXj  : si plus aucune commande n'est passée
                               -> sert à prioriser les commandes à passer

Usage :
  python risque_rupture.py historique_parapharmacie_5ans.csv
  python risque_rupture.py historique.csv --date-ref 2026-11-16 --simulations 5000
"""

import argparse
import json
import os

import numpy as np
import pandas as pd

HORIZONS = [15, 30, 60]          # jours
SEUIL_PROBABLE = 0.50            # proba >= 50 %  -> "rupture probable"
SEUIL_SURVEILLER = 0.20          # proba >= 20 %  -> "à surveiller"
SEMAINES_NIVEAU = 8              # fenêtre du niveau de demande récent
RETARD_MAX_J = 35                # au-delà, une commande non reçue est considérée perdue


# ---------------------------------------------------------------------------
# 1. Chargement
# ---------------------------------------------------------------------------
def charger(chemin):
    df = pd.read_csv(chemin, sep=";", decimal=",", encoding="utf-8-sig",
                     parse_dates=["semaine", "date_reception_prevue"])
    return df.sort_values(["code_produit", "semaine"]).reset_index(drop=True)


def receptions(df):
    """Une ligne par commande reçue.

    Attention : une même réception peut solder plusieurs commandes,
    la colonne contient alors « CMD000123;CMD000124 ».
    """
    r = df.dropna(subset=["commandes_receptionnees"])[["commandes_receptionnees", "semaine"]]
    r = r.assign(num_commande=r["commandes_receptionnees"].str.split(";")).explode("num_commande")
    return r[["num_commande", "semaine"]].rename(columns={"semaine": "date_recue"})


# ---------------------------------------------------------------------------
# 2. Modèle de demande
# ---------------------------------------------------------------------------
def indices_saisonniers(df):
    """Indice par catégorie et semaine de l'année (1.0 = semaine moyenne).

    On utilise la DEMANDE et non les ventes : pendant une rupture les ventes
    sont artificiellement basses (demande censurée), ce qui fausserait la
    prévision. On exclut aussi les semaines promo, non représentatives.
    """
    d = df[df["promo"] == 0].copy()
    d["ratio"] = d["demande"] / d.groupby("code_produit")["demande"].transform("mean")
    idx = d.groupby(["categorie", "num_semaine"])["ratio"].mean().unstack(fill_value=1.0)
    # lissage circulaire sur 3 semaines pour enlever le bruit
    idx = (idx.T.rolling(3, center=True, min_periods=1).mean().T)
    return idx.div(idx.mean(axis=1), axis=0)


def parametres_demande(df, idx_saison):
    """Pour chaque produit : niveau désaisonnalisé + écart-type de l'erreur."""
    d = df[df["promo"] == 0].copy()
    d["idx"] = [idx_saison.at[c, s] for c, s in zip(d["categorie"], d["num_semaine"])]
    d["desais"] = d["demande"] / d["idx"]

    params = {}
    for code, g in d.groupby("code_produit"):
        niveau = g["desais"].tail(SEMAINES_NIVEAU).mean()
        # erreur d'une prévision "niveau glissant x saison" sur l'historique
        prev = g["desais"].shift(1).rolling(SEMAINES_NIVEAU).mean() * g["idx"]
        erreur = (g["demande"] - prev).dropna()
        sigma = max(erreur.std(), 0.15 * niveau)   # plancher de prudence
        params[code] = {"niveau": niveau, "sigma_sem": sigma,
                        "categorie": g["categorie"].iloc[0]}
    return params


# ---------------------------------------------------------------------------
# 3. Fiabilité fournisseurs et commandes ouvertes
# ---------------------------------------------------------------------------
def fiabilite_fournisseurs(df, date_ref):
    """Distribution des retards (jours) et taux de non-livraison par fournisseur."""
    cmd = df.dropna(subset=["num_commande"])[
        ["fournisseur", "num_commande", "date_reception_prevue"]]
    m = cmd.merge(receptions(df), on="num_commande", how="left")
    m["retard_j"] = (m["date_recue"] - m["date_reception_prevue"]).dt.days.clip(lower=0)
    # on ne juge que les commandes dont l'échéance est largement passée
    jugeables = m[m["date_reception_prevue"] < date_ref - pd.Timedelta(days=RETARD_MAX_J)]

    fiab = {}
    for f, g in jugeables.groupby("fournisseur"):
        fiab[f] = {"taux_perte": g["date_recue"].isna().mean(),
                   "retards": g["retard_j"].dropna().to_numpy().astype(int)}
    return fiab


def commandes_ouvertes(df, date_ref):
    """Commandes passées, pas encore reçues, et encore susceptibles d'arriver."""
    recues = set(receptions(df)["num_commande"])
    cmd = df.dropna(subset=["num_commande"])
    ouvertes = cmd[~cmd["num_commande"].isin(recues)
                   & (cmd["date_reception_prevue"] >= date_ref - pd.Timedelta(days=RETARD_MAX_J))]
    return ouvertes[["code_produit", "fournisseur", "qte_commandee", "date_reception_prevue"]]


# ---------------------------------------------------------------------------
# 4. Simulation
# ---------------------------------------------------------------------------
def politique_reappro(df):
    """Déduit de l'historique la règle de commande de chaque produit.

    L'historique montre une règle en SEMAINES DE COUVERTURE :
      couverture = (stock + en-cours) / demande moyenne des 4 dernières semaines
    - couv_commande : on commande quand la couverture passe sous ce seuil
                      (80e centile des couvertures observées juste avant commande)
    - couv_cible    : couverture visée après commande (médiane observée)
    Le seuil en unités suit donc automatiquement la saisonnalité.
    """
    d = df.copy()
    d["dem4"] = d.groupby("code_produit")["demande"].transform(lambda x: x.rolling(4).mean())
    d["pos_apres"] = d["stock_fin"] + d["en_cours_fournisseur"]
    d["pos_avant"] = d["pos_apres"] - d["qte_commandee"]
    cmd = d[(d["qte_commandee"] > 0) & (d["dem4"] > 0)]
    return pd.DataFrame({
        "couv_commande": (cmd["pos_avant"] / cmd["dem4"]).groupby(cmd["code_produit"]).quantile(0.8),
        "couv_cible": (cmd["pos_apres"] / cmd["dem4"]).groupby(cmd["code_produit"]).median(),
    })


def tirer_livraison(fiab_f, jour_prevu, n_sim, rng):
    """Jour d'arrivée simulé (retard historique) et booléen 'livrée'."""
    retards = fiab_f["retards"]
    if jour_prevu < 0:                          # déjà en retard : retard au moins égal
        retards = retards[retards >= -jour_prevu]
        if len(retards) == 0:
            retards = np.array([-jour_prevu + 7])
    jour = jour_prevu + rng.choice(retards, size=n_sim)
    livree = rng.random(n_sim) >= fiab_f["taux_perte"]
    return np.maximum(jour, 0), livree


def simuler_produit(stock0, p, commandes, fiab_f, date_ref, idx_saison,
                    n_sim, rng, regle=None, delai_j=14, colis=1):
    """Simule n_sim trajectoires de stock jour par jour.

    regle=None      -> scénario « sans nouvelle commande »
    regle=(cs, cS)  -> scénario « réappro habituel » : chaque lundi, on prend la
                       demande prévue des 4 prochaines semaines ; si la couverture
                       < cs semaines, on recommande jusqu'à cS semaines (arrondi
                       au colis). Le backtest montre que cette version anticipée
                       reproduit mieux la pratique réelle que la demande passée.
    Renvoie (proba de rupture par horizon, jour médian de 1re rupture).
    """
    h_max = max(HORIZONS)
    marge = h_max + 60                          # place pour les arrivées tardives
    jours = pd.date_range(date_ref, periods=h_max, freq="D")
    semaines_annee = np.minimum(jours.isocalendar().week.to_numpy(), 52)
    idx = idx_saison.loc[p["categorie"], semaines_annee].to_numpy()

    # demande journalière : loi Gamma (positive, asymétrique, adaptée aux ventes)
    moy_j = p["niveau"] * idx / 7
    jours_ext = pd.date_range(date_ref, periods=h_max + 28, freq="D")
    sem_ext = np.minimum(jours_ext.isocalendar().week.to_numpy(), 52)
    moy_j_etendue = p["niveau"] * idx_saison.loc[p["categorie"], sem_ext].to_numpy() / 7
    var_j = p["sigma_sem"] ** 2 / 7
    demande = rng.gamma(moy_j ** 2 / var_j, var_j / moy_j, size=(n_sim, h_max))

    livre = np.zeros((n_sim, marge))            # quantités réellement reçues
    sort_encours = np.zeros((n_sim, marge))     # quantités qui quittent l'en-cours
    lignes = np.arange(n_sim)

    def planifier(qte, jour_prevu):
        qte = np.broadcast_to(qte, (n_sim,))
        jour, ok = tirer_livraison(fiab_f, jour_prevu, n_sim, rng)
        jour = np.minimum(jour, marge - 1)
        np.add.at(livre, (lignes, jour), qte * ok)
        # une commande perdue reste « en cours » jusqu'à sa date (le pharmacien l'attend)
        np.add.at(sort_encours, (lignes, jour), qte)

    encours = np.zeros(n_sim)
    for _, c in commandes.iterrows():
        planifier(float(c["qte_commandee"]), (c["date_reception_prevue"] - date_ref).days)
        encours += c["qte_commandee"]

    stock = np.full(n_sim, float(stock0))
    premier = np.full(n_sim, np.inf)
    for j in range(h_max):
        if regle is not None and j % 7 == 0:    # revue hebdomadaire
            cs, cS = regle
            # demande hebdo attendue sur les 4 prochaines semaines (anticipation)
            dem4 = moy_j_etendue[j:j + 28].sum() / 4
            position = stock + encours
            besoin = np.where(position < cs * dem4, cS * dem4 - position, 0)
            qte = np.ceil(besoin / colis) * colis
            if qte.any():
                planifier(qte, j + delai_j)
                encours += qte
        stock += livre[:, j]
        encours -= sort_encours[:, j]
        stock -= demande[:, j]
        rupt = (stock <= 0) & np.isinf(premier)
        premier[rupt] = j + 1
        stock = np.maximum(stock, 0)            # pas de stock négatif : ventes perdues

    probas = {h: float((premier <= h).mean()) for h in HORIZONS}
    return probas, float(np.median(premier))


# ---------------------------------------------------------------------------
# 5. Programme principal
# ---------------------------------------------------------------------------
def niveau_risque(p):
    if p >= SEUIL_PROBABLE:
        return "probable"
    if p >= SEUIL_SURVEILLER:
        return "à surveiller"
    return "faible"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fichier")
    ap.add_argument("--date-ref", help="date de calcul (défaut : semaine suivant la dernière semaine connue)")
    ap.add_argument("--simulations", type=int, default=5000)
    ap.add_argument("--sortie", default="risques_rupture")
    ap.add_argument("--graine", type=int, default=42)
    args = ap.parse_args()

    df = charger(args.fichier)
    derniere = df["semaine"].max()
    date_ref = pd.Timestamp(args.date_ref) if args.date_ref else derniere + pd.Timedelta(days=7)
    rng = np.random.default_rng(args.graine)

    idx_saison = indices_saisonniers(df)
    params = parametres_demande(df, idx_saison)
    fiab = fiabilite_fournisseurs(df, date_ref)
    ouvertes = commandes_ouvertes(df, date_ref)
    etat = df[df["semaine"] == derniere].set_index("code_produit")

    regles = politique_reappro(df)
    defaut_f = {"taux_perte": 0.0, "retards": np.array([0])}

    lignes = []
    for code, e in etat.iterrows():
        p = params[code]
        cmds = ouvertes[ouvertes["code_produit"] == code]
        f = fiab.get(e["fournisseur"], defaut_f)
        commun = dict(stock0=e["stock_fin"], p=p, commandes=cmds, fiab_f=f,
                      date_ref=date_ref, idx_saison=idx_saison,
                      n_sim=args.simulations, rng=rng)
        # scénario A : on ne commande plus rien (alerte « si je ne fais rien »)
        pr_sans, _ = simuler_produit(**commun)
        # scénario B : on continue à commander comme d'habitude
        r = regles.loc[code]
        pr_avec, j_med = simuler_produit(**commun,
                                         regle=(r["couv_commande"], r["couv_cible"]),
                                         delai_j=int(e["delai_standard_sem"]) * 7,
                                         colis=int(e["conditionnement"]))
        conso_j = p["niveau"] / 7
        lignes.append({
            "code_produit": code, "libelle": e["libelle"], "categorie": e["categorie"],
            "marque": e["marque"], "fournisseur": e["fournisseur"],
            "stock_actuel": int(e["stock_fin"]),
            "en_cours_fournisseur": int(cmds["qte_commandee"].sum()),
            "demande_moy_jour": round(conso_j, 1),
            "couverture_jours": round(e["stock_fin"] / conso_j, 1) if conso_j else None,
            **{f"proba_rupture_{h}j": round(pr_avec[h], 3) for h in HORIZONS},
            **{f"risque_{h}j": niveau_risque(pr_avec[h]) for h in HORIZONS},
            **{f"proba_sans_commande_{h}j": round(pr_sans[h], 3) for h in HORIZONS},
            "jour_rupture_median": None if np.isinf(j_med) else int(j_med),
        })

    res = pd.DataFrame(lignes).sort_values(f"proba_rupture_{HORIZONS[0]}j", ascending=False)
    # crée le dossier de sortie s'il manque ; ne fait rien s'il existe déjà
    os.makedirs(os.path.dirname(args.sortie) or ".", exist_ok=True)
    res.to_csv(f"{args.sortie}.csv", sep=";", decimal=",", index=False, encoding="utf-8-sig")

    tuiles = {
        "date_calcul": str(date_ref.date()),
        "ruptures_actuelles": int((res["stock_actuel"] <= 0).sum()),
        **{f"rupture_probable_{h}j": int((res[f"proba_rupture_{h}j"] >= SEUIL_PROBABLE).sum())
           for h in HORIZONS},
        **{f"a_surveiller_{h}j": int(res[f"risque_{h}j"].eq("à surveiller").sum())
           for h in HORIZONS},
    }
    with open(f"{args.sortie}_tuiles.json", "w", encoding="utf-8") as fh:
        json.dump(tuiles, fh, ensure_ascii=False, indent=2)

    print(f"Date de calcul : {date_ref.date()}  |  {len(res)} produits  |  "
          f"{args.simulations} simulations/produit")
    print(json.dumps(tuiles, ensure_ascii=False, indent=2))
    cols = ["code_produit", "libelle", "stock_actuel", "couverture_jours"] + \
           [f"proba_rupture_{h}j" for h in HORIZONS]
    print("\nTop 10 des produits les plus à risque :")
    print(res[cols].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
