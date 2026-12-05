"""Risque de rupture de stock à 15, 30 et 60 jours, pour chaque produit encore en stock.

Méthode (simulation de Monte-Carlo) :
  1. Prévision de la demande hebdomadaire = niveau récent x saisonnalité de la catégorie.
  2. Incertitude de la demande = écart-type des erreurs passées de cette prévision.
  3. Approvisionnement = commandes fournisseur ouvertes + futures commandes selon la règle
     habituelle (en semaines de couverture), avec un retard et un risque de non-livraison
     tirés de l'historique du fournisseur.
  4. On simule N scénarios jour par jour ; la probabilité de rupture à H jours est la part
     des scénarios où le stock atteint 0 avant H jours.

Deux scénarios :
  proba_rupture_XXj        en continuant la politique de commande habituelle -> tuiles
  proba_sans_commande_XXj  si plus aucune commande n'est passée -> prioriser les commandes

Les produits DÉJÀ en rupture (stock_fin <= 0 la dernière semaine connue) ne sont pas un risque :
ils sont exclus du calcul et seulement comptés dans « ruptures_actuelles ».

Entrées : tables du schéma en étoile (fait_ventes_stock, dim_produit, fait_commandes, fait_receptions).
Usage : donnees = charger_donnees(charger_etoile()) ; resultats, tuiles = calculer_risques(donnees)
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .chargement import Etoile, lire_table

HORIZONS = (15, 30, 60)          # jours
SEUIL_PROBABLE = 0.50            # proba >= 50 % -> « probable »
SEUIL_SURVEILLER = 0.20          # proba >= 20 % -> « à surveiller »
SEMAINES_NIVEAU = 8              # fenêtre du niveau de demande récent
RETARD_MAX_J = 35                # au-delà, une commande non reçue est considérée perdue
FOURNISSEUR_INCONNU = {"taux_perte": 0.0, "retards": np.array([0])}


# ---------- 1. Données ----------
@dataclass
class Donnees:
    """Les tables utiles au calcul, dates converties.

    ventes      fait_ventes_stock + attributs produit + num_semaine + qte_commandee de la semaine
    commandes   fait_commandes + code_fournisseur
    receptions  fait_receptions : 1 ligne = 1 commande reçue
    """
    ventes: pd.DataFrame
    commandes: pd.DataFrame
    receptions: pd.DataFrame

    def avant(self, date: pd.Timestamp) -> "Donnees":
        """Ce que l'on savait à `date` (sert au backtest)."""
        return Donnees(ventes=self.ventes[self.ventes["semaine"] < date],
                       commandes=self.commandes[self.commandes["semaine_commande"] < date],
                       receptions=self.receptions[self.receptions["semaine_reception"] < date])


def charger_donnees(etoile: Etoile, dossier: Path = config.DOSSIER_PROCESSED) -> Donnees:
    """Complète l'étoile avec les commandes et réceptions, et prépare les colonnes utiles."""
    commandes = lire_table("fait_commandes", dossier)
    receptions = lire_table("fait_receptions", dossier)
    commandes["semaine_commande"] = pd.to_datetime(commandes["semaine_commande"])
    commandes["date_reception_prevue"] = pd.to_datetime(commandes["date_reception_prevue"])
    receptions["semaine_reception"] = pd.to_datetime(receptions["semaine_reception"])

    attributs = etoile.produits[["code_produit", "libelle", "categorie", "marque", "code_fournisseur",
                                 "delai_standard_sem", "conditionnement"]]
    commandes = commandes.merge(attributs[["code_produit", "code_fournisseur"]], on="code_produit", how="left")

    # au plus une commande par produit et par semaine (contrôlé ci-dessous)
    qte = commandes.set_index(["semaine_commande", "code_produit"])["qte_commandee"]
    if not qte.index.is_unique:
        raise ValueError("plusieurs commandes pour un même produit la même semaine")
    ventes = etoile.ventes.merge(attributs, on="code_produit", how="left")
    ventes["num_semaine"] = ventes["semaine"].dt.isocalendar()["week"].astype(int)
    ventes["qte_commandee"] = (qte.reindex(pd.MultiIndex.from_frame(ventes[["semaine", "code_produit"]]))
                               .fillna(0).to_numpy())
    ventes = ventes.sort_values(["code_produit", "semaine"]).reset_index(drop=True)
    return Donnees(ventes=ventes, commandes=commandes, receptions=receptions)


# ---------- 2. Modèle de demande ----------
def indices_saisonniers(ventes: pd.DataFrame) -> pd.DataFrame:
    """Indice par catégorie et semaine de l'année (1.0 = semaine moyenne).

    On utilise la DEMANDE et non les ventes : pendant une rupture, les ventes sont plafonnées
    par le stock (demande censurée). Les semaines promo, non représentatives, sont exclues.
    """
    d = ventes[ventes["promo"] == 0].copy()
    d["ratio"] = d["demande"] / d.groupby("code_produit")["demande"].transform("mean")
    idx = d.groupby(["categorie", "num_semaine"])["ratio"].mean().unstack(fill_value=1.0)
    idx = idx.T.rolling(3, center=True, min_periods=1).mean().T      # lissage sur 3 semaines
    return idx.div(idx.mean(axis=1), axis=0)


def parametres_demande(ventes: pd.DataFrame, idx_saison: pd.DataFrame) -> dict:
    """Pour chaque produit : niveau désaisonnalisé et écart-type de l'erreur de prévision."""
    d = ventes[ventes["promo"] == 0].copy()
    d["idx"] = [idx_saison.at[c, s] for c, s in zip(d["categorie"], d["num_semaine"])]
    d["desais"] = d["demande"] / d["idx"]

    params = {}
    for code, g in d.groupby("code_produit"):
        niveau = g["desais"].tail(SEMAINES_NIVEAU).mean()
        # erreur d'une prévision « niveau glissant x saison » sur l'historique
        prev = g["desais"].shift(1).rolling(SEMAINES_NIVEAU).mean() * g["idx"]
        erreur = (g["demande"] - prev).dropna()
        params[code] = {"niveau": niveau,
                        "sigma_sem": max(erreur.std(), 0.15 * niveau),   # plancher de prudence
                        "categorie": g["categorie"].iloc[0]}
    return params


# ---------- 3. Fournisseurs, commandes ouvertes, règle de réappro ----------
def fiabilite_fournisseurs(d: Donnees, date_ref: pd.Timestamp) -> dict:
    """Retards observés (jours) et taux de non-livraison, par fournisseur."""
    recues = d.receptions[["num_commande", "semaine_reception"]].rename(columns={"semaine_reception": "date_recue"})
    m = d.commandes.merge(recues, on="num_commande", how="left")
    m["retard_j"] = (m["date_recue"] - m["date_reception_prevue"]).dt.days.clip(lower=0)
    # on ne juge que les commandes dont l'échéance est largement passée
    jugeables = m[m["date_reception_prevue"] < date_ref - pd.Timedelta(days=RETARD_MAX_J)]
    return {f: {"taux_perte": g["date_recue"].isna().mean(),
                "retards": g["retard_j"].dropna().to_numpy().astype(int)}
            for f, g in jugeables.groupby("code_fournisseur")}


def commandes_ouvertes(d: Donnees, date_ref: pd.Timestamp) -> pd.DataFrame:
    """Commandes passées, pas encore reçues, et encore susceptibles d'arriver."""
    c = d.commandes
    ouvertes = c[~c["num_commande"].isin(d.receptions["num_commande"])
                 & (c["date_reception_prevue"] >= date_ref - pd.Timedelta(days=RETARD_MAX_J))]
    return ouvertes[["code_produit", "code_fournisseur", "qte_commandee", "date_reception_prevue"]]


def politique_reappro(ventes: pd.DataFrame) -> pd.DataFrame:
    """Règle de commande de chaque produit, déduite de l'historique, en SEMAINES DE COUVERTURE.

    couverture = (stock + en-cours) / demande moyenne des 4 dernières semaines
      couv_commande : on commande sous ce seuil (80e centile des couvertures juste avant commande)
      couv_cible    : couverture visée après commande (médiane observée)
    Le seuil en unités suit donc automatiquement la saisonnalité.
    """
    v = ventes.copy()
    v["dem4"] = v.groupby("code_produit")["demande"].transform(lambda x: x.rolling(4).mean())
    v["pos_apres"] = v["stock_fin"] + v["en_cours_fournisseur"]
    v["pos_avant"] = v["pos_apres"] - v["qte_commandee"]
    cmd = v[(v["qte_commandee"] > 0) & (v["dem4"] > 0)]
    return pd.DataFrame({
        "couv_commande": (cmd["pos_avant"] / cmd["dem4"]).groupby(cmd["code_produit"]).quantile(0.8),
        "couv_cible": (cmd["pos_apres"] / cmd["dem4"]).groupby(cmd["code_produit"]).median(),
    })


# ---------- 4. Simulation ----------
def tirer_livraison(fiab_f: dict, jour_prevu: int, n_sim: int, rng: np.random.Generator):
    """Jour d'arrivée simulé (retard historique) et booléen « livrée »."""
    retards = fiab_f["retards"]
    if jour_prevu < 0:                          # déjà en retard : retard au moins égal
        retards = retards[retards >= -jour_prevu]
        if len(retards) == 0:
            retards = np.array([-jour_prevu + 7])
    jour = jour_prevu + rng.choice(retards, size=n_sim)
    livree = rng.random(n_sim) >= fiab_f["taux_perte"]
    return np.maximum(jour, 0), livree


def simuler_produit(stock0, p, commandes, fiab_f, date_ref, idx_saison, n_sim, rng,
                    regle=None, delai_j=14, colis=1):
    """Simule n_sim trajectoires de stock jour par jour.

    regle=None      -> scénario « sans nouvelle commande »
    regle=(cs, cS)  -> scénario « réappro habituel » : chaque lundi, on prend la demande prévue
                       des 4 prochaines semaines ; si la couverture < cs semaines, on recommande
                       jusqu'à cS semaines (arrondi au colis).
    Rend (proba de rupture par horizon, jour médian de 1re rupture).
    """
    h_max = max(HORIZONS)
    marge = h_max + 60                          # place pour les arrivées tardives
    jours = pd.date_range(date_ref, periods=h_max, freq="D")
    idx = idx_saison.loc[p["categorie"], np.minimum(jours.isocalendar().week.to_numpy(), 52)].to_numpy()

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
            dem4 = moy_j_etendue[j:j + 28].sum() / 4    # demande hebdo attendue sur 4 semaines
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

    return {h: float((premier <= h).mean()) for h in HORIZONS}, float(np.median(premier))


# ---------- 5. Résultats ----------
def niveau_risque(p: float) -> str:
    if p >= SEUIL_PROBABLE:
        return "probable"
    if p >= SEUIL_SURVEILLER:
        return "à surveiller"
    return "faible"


def date_par_defaut(d: Donnees) -> pd.Timestamp:
    """La semaine qui suit la dernière semaine connue."""
    return d.ventes["semaine"].max() + pd.Timedelta(days=7)


def calculer_risques(d: Donnees, date_ref: pd.Timestamp = None, n_sim: int = 5000, graine: int = 42,
                     sans_commande: bool = True):
    """Rend (resultats, tuiles).

    resultats : 1 ligne par produit EN STOCK, trié du plus au moins risqué à 15 jours ;
    tuiles    : les compteurs de la page d'accueil.
    sans_commande=False ne calcule pas le scénario « sans commande » (deux fois plus rapide).
    """
    date_ref = pd.Timestamp(date_ref) if date_ref is not None else date_par_defaut(d)
    rng = np.random.default_rng(graine)
    v = d.ventes
    derniere = v["semaine"].max()

    idx_saison = indices_saisonniers(v)
    params = parametres_demande(v, idx_saison)
    fiab = fiabilite_fournisseurs(d, date_ref)
    ouvertes = commandes_ouvertes(d, date_ref)
    regles = politique_reappro(v)

    etat = v[v["semaine"] == derniere].set_index("code_produit")
    # les ruptures effectives ne sont pas un « risque » : comptées à part, non simulées
    en_rupture = etat["stock_fin"] <= 0
    etat = etat[~en_rupture]

    lignes = []
    for code, e in etat.iterrows():
        p = params[code]
        cmds = ouvertes[ouvertes["code_produit"] == code]
        commun = dict(stock0=e["stock_fin"], p=p, commandes=cmds,
                      fiab_f=fiab.get(e["code_fournisseur"], FOURNISSEUR_INCONNU),
                      date_ref=date_ref, idx_saison=idx_saison, n_sim=n_sim, rng=rng)
        pr_sans = simuler_produit(**commun)[0] if sans_commande else {}
        r = regles.loc[code]
        pr_avec, j_med = simuler_produit(**commun, regle=(r["couv_commande"], r["couv_cible"]),
                                         delai_j=int(e["delai_standard_sem"]) * 7,
                                         colis=int(e["conditionnement"]))
        conso_j = p["niveau"] / 7
        lignes.append({
            "code_produit": code, "libelle": e["libelle"], "categorie": e["categorie"],
            "marque": e["marque"], "fournisseur": e["code_fournisseur"],
            "stock_actuel": int(e["stock_fin"]),
            "en_cours_fournisseur": int(cmds["qte_commandee"].sum()),
            "demande_moy_jour": round(conso_j, 1),
            "couverture_jours": round(e["stock_fin"] / conso_j, 1) if conso_j else None,
            **{f"proba_rupture_{h}j": round(pr_avec[h], 3) for h in HORIZONS},
            **{f"risque_{h}j": niveau_risque(pr_avec[h]) for h in HORIZONS},
            **{f"proba_sans_commande_{h}j": round(pr_sans[h], 3) for h in pr_sans},
            "jour_rupture_median": None if np.isinf(j_med) else int(j_med),
        })

    res = pd.DataFrame(lignes).sort_values(f"proba_rupture_{HORIZONS[0]}j", ascending=False)
    tuiles = {
        "date_calcul": str(date_ref.date()),
        "ruptures_actuelles": int(en_rupture.sum()),
        **{f"rupture_probable_{h}j": int((res[f"proba_rupture_{h}j"] >= SEUIL_PROBABLE).sum()) for h in HORIZONS},
        **{f"a_surveiller_{h}j": int(res[f"risque_{h}j"].eq("à surveiller").sum()) for h in HORIZONS},
    }
    return res, tuiles


# ---------- 6. Tuile de la page d'accueil ----------
def selection_tuile(res: pd.DataFrame, horizon: int = 15, top: int = 5) -> pd.DataFrame:
    """Les `top` produits les plus à risque à `horizon` jours (à égalité : la plus faible couverture)."""
    if horizon not in HORIZONS:
        raise ValueError(f"horizon {horizon} inconnu : choisir parmi {HORIZONS}")
    col = f"proba_rupture_{horizon}j"
    return res.sort_values([col, "couverture_jours"], ascending=[False, True]).head(top)
