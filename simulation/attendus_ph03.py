"""Valeurs attendues de la pharmacie test PH03, calculées par FORMULE (sans lire les ventes générées).

Règles de PH03 (voir generer_3PH_historique5ans.py) :
  - ouverte du lundi au samedi, du 15/11/2021 au 14/11/2026 ; 150 produits (PARA0001 à PARA0150) ;
  - chaque produit vend 4 unités par jour (24 par semaine) ; prix 10,00 € TTC (achat 5,00 € HT),
    11,00 € TTC (achat 5,50 € HT) à partir du 01/01/2025 ;
  - 150 tickets par jour, un toutes les 4 min de 9h00 à 18h56 ; ticket = 2 produits x 2 unités ;
  - tête de gondole : chaque TG (10) expose 1 produit la 1re semaine de chaque mois -> ce produit
    vend 8 unités par jour cette semaine-là (+24 unités par diffusion) ;
  - rupture contrôlée : PARA0092, semaine du 24/03/2025 -> 0 vente, 24 unités non servies (manquants).

Usage : python simulation/attendus_ph03.py [produits.csv]  -> écrit resultats_attendus_PH03.csv
"""
import sys
from pathlib import Path

import pandas as pd

try:                                       # suivi MLflow (src/dynproject/suivi.py)
    from dynproject import suivi
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from dynproject import suivi

DEBUT, FIN = pd.Timestamp("2021-11-15"), pd.Timestamp("2026-11-14")
HAUSSE = pd.Timestamp("2025-01-01")
PROD_RUPTURE, SEMAINE_RUPTURE = "PARA0092", pd.Timestamp("2025-03-24")
NB_PRODUITS, NB_TG = 150, 10


def jours_ouverts() -> pd.DatetimeIndex:
    j = pd.date_range(DEBUT, FIN, freq="D")
    return j[j.weekday < 6]


def semaines_tg() -> pd.DatetimeIndex:
    """Les lundis compris entre le 1er et le 7 du mois : semaines de diffusion en tête de gondole."""
    lundis = pd.date_range(DEBUT, FIN, freq="W-MON")
    return lundis[lundis.day <= 7]


def prix_ttc(an: int) -> float:
    return 11.0 if an >= HAUSSE.year else 10.0


def ht(montant: float, tva: float) -> float:
    return round(montant / (1 + tva / 100), 2)


def attendus_par_annee(taux_tva: pd.Series) -> pd.DataFrame:
    """taux_tva : TVA des 150 produits de PH03 (index = code_produit)."""
    j = jours_ouverts()
    tg = semaines_tg()
    lignes = []
    for an in sorted(set(j.year)):
        n = int((j.year == an).sum())
        m = int((tg.year == an).sum())                      # semaines de diffusion dans l'année
        rupt = 1 if SEMAINE_RUPTURE.year == an else 0
        p = prix_ttc(an)
        articles = 600 * n + NB_TG * 24 * m - 24 * rupt
        # CA HT : somme des lignes arrondies. Ligne normale = 2 unités ; ligne TG = 4 unités.
        ht_normal = sum(ht(2 * p, t) for t in taux_tva) * 2 * n          # 2 lignes / produit / jour
        # chaque diffusion : 6 jours x 2 lignes passent de 2 à 4 unités (produit en TG : taux moyen des produits TG)
        lignes.append(dict(annee=an, jours_ouverts=n, semaines_tg=m, nb_diffusions=NB_TG * m,
                           nb_tickets=150 * n, nb_lignes=300 * n - 12 * rupt, nb_articles=articles,
                           ca_ttc=round(articles * p, 2), ht_lignes_normales=round(ht_normal, 2),
                           unites_non_servies=24 * rupt, semaines_rupture=rupt,
                           ca_jour_nominal_ttc=600 * p, panier_nominal_ttc=4 * p))
    return pd.DataFrame(lignes)


if __name__ == "__main__":
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw/3PH_historique5ans/produits.csv")
    with suivi.execution("attendus_ph03", pharmacie="PH03", source=src) as s:
        prod = pd.read_csv(src, sep=";", decimal=",")
        tva = prod.set_index("code_produit")["taux_tva"].iloc[:NB_PRODUITS]
        a = attendus_par_annee(tva).drop(columns="ht_lignes_normales")
        a.to_csv("resultats_attendus_PH03.csv", sep=";", decimal=",", index=False)
        print(a.to_string(index=False))
        for _, r in a.iterrows():           # une courbe par indicateur, un point par année
            s.mesures(r.drop("annee").to_dict(), etape=int(r["annee"]))
        s.fichier("resultats_attendus_PH03.csv")
