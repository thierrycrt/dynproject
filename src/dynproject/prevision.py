"""Prévision de la demande des prochaines semaines (apprentissage supervisé).

Question : à la fin de la semaine t, combien chaque produit sera-t-il demandé en t+1, t+2, t+3, t+4 ?

Vocabulaire utilisé dans ce module :
  origine  = la semaine t où l'on fait la prévision (on connaît tout jusqu'à t inclus, rien après) ;
  cible    = la semaine prévue, t + horizon ;
  horizon  = l'écart en semaines (1 = la semaine prochaine).

Une ligne de la table d'apprentissage = (produit, origine, horizon). Ses variables ne doivent utiliser
QUE des informations connues à l'origine : c'est la règle anti-fuite de données (test_prevision.py la vérifie).
Seule exception assumée : la promo de la semaine cible, qu'on suppose planifiée à l'avance.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .chargement import Etoile
from .diffusions import SEMAINE

HORIZONS = (1, 2, 3, 4)

# Variables d'entrée du modèle, avec ce qu'elles apportent
VARIABLES = {
    "horizon": "à combien de semaines on prévoit (plus c'est loin, plus c'est incertain)",
    "d_0": "demande de la semaine d'origine t (la plus récente connue)",
    "d_1": "demande en t-1",
    "d_2": "demande en t-2",
    "d_3": "demande en t-3",
    "moy_4": "moyenne des 4 dernières semaines : le niveau récent",
    "moy_12": "moyenne des 12 dernières semaines : le niveau du trimestre",
    "moy_52": "moyenne des 52 dernières semaines : le niveau annuel du produit",
    "an_dernier": "demande autour de la semaine cible l'an dernier (moyenne de 3 semaines) : la saison",
    "facteur_niveau": "4 dernières semaines / les mêmes il y a un an : la tendance",
    "naif_saisonnier": "an_dernier x facteur_niveau : la prévision simple de reference.py",
    "promo_cible": "promo prévue la semaine cible (supposée planifiée à l'avance)",
    "promo_0": "promo la semaine d'origine",
    "num_semaine_cible": "n° de semaine ISO de la cible (1 à 53)",
    "mois_cible": "mois de la cible",
    "categorie": "catégorie du produit (variable qualitative)",
    "prix_vente_ttc": "prix du produit",
}


# ---------- 1. Table d'apprentissage ----------
def table_apprentissage(etoile: Etoile, horizons=HORIZONS) -> pd.DataFrame:
    """Une ligne par (produit, semaine d'origine, horizon), variables du passé + cible.

    Tout est calculé par produit avec shift() : shift(k) avec k > 0 regarde k semaines EN ARRIÈRE,
    shift(-h) regarde h semaines EN AVANT (utilisé seulement pour la cible et la promo planifiée).
    """
    v = (etoile.ventes[["code_produit", "semaine", "demande", "promo"]]
         .merge(etoile.produits[["code_produit", "categorie", "prix_vente_ttc"]], on="code_produit")
         .sort_values(["code_produit", "semaine"]).reset_index(drop=True))
    g = v.groupby("code_produit")["demande"]

    # Variables qui ne dépendent pas de l'horizon : uniquement le passé (shift >= 0)
    base = v[["code_produit", "semaine", "categorie", "prix_vente_ttc"]].copy()
    for k in range(4):
        base[f"d_{k}"] = g.shift(k)
    for n in (4, 12, 52):
        base[f"moy_{n}"] = g.transform(lambda s, n=n: s.rolling(n).mean())
    base["promo_0"] = v["promo"]
    base["facteur_niveau"] = base["moy_4"] / g.shift(52).groupby(v["code_produit"]).transform(
        lambda s: s.rolling(4).mean())

    lignes = []
    for h in horizons:
        t = base.copy()
        t["horizon"] = h
        t["semaine_cible"] = t["semaine"] + h * SEMAINE
        # La demande autour de la cible, l'an dernier : semaines c-53, c-52, c-51 avec c = t + h
        # -> en partant de t : shift(53 - h), shift(52 - h), shift(51 - h), tous >= 0 car h <= 51
        t["an_dernier"] = (g.shift(53 - h) + g.shift(52 - h) + g.shift(51 - h)) / 3
        t["promo_cible"] = v.groupby("code_produit")["promo"].shift(-h)
        t["cible"] = g.shift(-h)                                  # la valeur à prévoir
        lignes.append(t)
    x = pd.concat(lignes, ignore_index=True)

    x["facteur_niveau"] = x["facteur_niveau"].replace([np.inf, -np.inf], np.nan)
    x["naif_saisonnier"] = x["an_dernier"] * x["facteur_niveau"].fillna(1.0)
    iso = x["semaine_cible"].dt.isocalendar()
    x["num_semaine_cible"] = iso["week"].astype(int)
    x["mois_cible"] = x["semaine_cible"].dt.month
    x["categorie"] = x["categorie"].astype("category")
    # On garde les lignes dont tout le passé nécessaire existe (au moins 56 semaines d'historique)
    return x.dropna(subset=["d_3", "moy_52", "an_dernier"]).reset_index(drop=True)


def matrice(x: pd.DataFrame) -> pd.DataFrame:
    """Les colonnes données au modèle, dans l'ordre de VARIABLES."""
    return x[list(VARIABLES)]


# ---------- 2. Découpage dans le temps ----------
def decouper(x: pd.DataFrame, debut_test: pd.Timestamp):
    """Apprentissage = cibles AVANT debut_test ; test = cibles à partir de debut_test.

    Jamais de tirage au hasard : avec des séries temporelles, le modèle verrait l'avenir.
    """
    connues = x["cible"].notna()
    app = x[connues & (x["semaine_cible"] < debut_test)]
    test = x[connues & (x["semaine_cible"] >= debut_test)]
    return app, test


# ---------- 3. Modèles ----------
def modele() -> HistGradientBoostingRegressor:
    """Gradient boosting d'arbres de décision (la même famille que XGBoost, inclus dans scikit-learn).

    loss="poisson" : adaptée aux comptages (une demande est un entier >= 0, sa variance croît avec son niveau).
    categorical_features="from_dtype" : la colonne 'categorie' (type category) est traitée comme qualitative.
    """
    return HistGradientBoostingRegressor(loss="poisson", learning_rate=0.05, max_iter=400, max_leaf_nodes=31,
                                         min_samples_leaf=40, l2_regularization=1.0,
                                         categorical_features="from_dtype", random_state=0)


def references(x: pd.DataFrame) -> dict:
    """Prévisions simples à battre : sans elles, impossible de dire si le modèle apporte quelque chose."""
    return {
        "naïf (= dernière semaine)": x["d_0"],
        "moyenne 4 semaines": x["moy_4"],
        "naïf saisonnier recalé": x["naif_saisonnier"],
    }


# ---------- 4. Évaluation ----------
def mesures(y: pd.Series, p: pd.Series) -> dict:
    """MAE   : erreur moyenne en unités par produit et par semaine ;
    WAPE  : somme des erreurs / somme des ventes (l'erreur en % du volume, lisible par le métier) ;
    biais : somme(prévision - réel) / somme(réel) (> 0 = on surestime, < 0 = on sous-estime)."""
    e = p - y
    return {"MAE": float(e.abs().mean()), "WAPE_%": float(e.abs().sum() / y.sum() * 100),
            "biais_%": float(e.sum() / y.sum() * 100)}


def mesures_detaillees(y: pd.Series, p) -> dict:
    """Mesures enregistrées dans MLflow (noms en minuscules, sans %) :

    mae         : erreur absolue moyenne, en unités par produit et par semaine ;
    rmse        : racine de l'erreur quadratique moyenne (pénalise davantage les grosses erreurs que mae) ;
    mape        : erreur absolue moyenne en % de la demande réelle, calculée sur les seules semaines où la
                  demande est > 0 (une demande nulle donnerait une division par zéro) ;
    pire_erreur : la plus grosse erreur absolue observée, en unités ;
    wape, biais : comme dans mesures() (en %).
    """
    y = pd.Series(y, dtype=float).reset_index(drop=True)
    p = pd.Series(p, dtype=float).reset_index(drop=True)
    ok = y.notna() & p.notna()
    y, p = y[ok], p[ok]
    e = p - y
    positifs = y > 0
    return {"mae": float(e.abs().mean()),
            "rmse": float(np.sqrt((e ** 2).mean())),
            "mape": float((e[positifs].abs() / y[positifs]).mean() * 100) if positifs.any() else float("nan"),
            "pire_erreur": float(e.abs().max()),
            "wape": float(e.abs().sum() / y.sum() * 100) if y.sum() else float("nan"),
            "biais": float(e.sum() / y.sum() * 100) if y.sum() else float("nan")}


def evaluer(test: pd.DataFrame, previsions: dict) -> pd.DataFrame:
    """Une ligne par (méthode, horizon) + une ligne « tous horizons »."""
    lignes = []
    for nom, p in previsions.items():
        for h, idx in list(test.groupby("horizon").groups.items()) + [("tous", test.index)]:
            lignes.append({"methode": nom, "horizon": h, **mesures(test.loc[idx, "cible"], p.loc[idx])})
    return pd.DataFrame(lignes)


# ---------- 5. Prévoir l'avenir ----------
def lignes_futures(x: pd.DataFrame) -> pd.DataFrame:
    """Les lignes dont l'origine est la dernière semaine connue : leurs cibles sont dans le futur.

    La promo des semaines futures n'est pas dans les données : on la suppose absente (0).
    """
    f = x[x["semaine"] == x["semaine"].max()].copy()
    f["promo_cible"] = f["promo_cible"].fillna(0)
    return f
