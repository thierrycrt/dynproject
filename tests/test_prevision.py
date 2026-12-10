"""Tests de la prévision : pas de fuite de données, découpage temporel correct."""
import pandas as pd

from dynproject import prevision
from dynproject.chargement import Etoile
from dynproject.diffusions import SEMAINE


def mini_etoile(demande):
    """Un seul produit, 120 semaines, demande donnée."""
    semaines = pd.date_range("2024-01-01", periods=len(demande), freq="7D")
    ventes = pd.DataFrame({"code_produit": "P1", "semaine": semaines, "demande": demande, "promo": 0})
    produits = pd.DataFrame({"code_produit": ["P1"], "categorie": ["Solaire"], "prix_vente_ttc": [10.0]})
    return Etoile(ventes=ventes, diffusions=pd.DataFrame(), produits=produits, emplacements=pd.DataFrame())


def test_les_variables_n_utilisent_pas_l_avenir():
    """Changer la demande APRÈS l'origine ne doit changer aucune variable de cette origine (seulement la cible)."""
    demande = list(range(10, 130))
    origine = pd.Timestamp("2024-01-01") + 100 * SEMAINE
    avant = prevision.table_apprentissage(mini_etoile(demande))
    futur_modifie = demande[:101] + [999] * 19                    # semaines 101 et suivantes changées
    apres = prevision.table_apprentissage(mini_etoile(futur_modifie))
    variables = [c for c in prevision.VARIABLES if c not in ("promo_cible", "horizon")]
    a = avant[avant["semaine"] == origine].set_index("horizon")[variables]
    b = apres[apres["semaine"] == origine].set_index("horizon")[variables]
    pd.testing.assert_frame_equal(a, b)


def test_la_cible_est_bien_la_demande_h_semaines_plus_tard():
    demande = list(range(10, 130))
    x = prevision.table_apprentissage(mini_etoile(demande))
    ligne = x[(x["semaine"] == pd.Timestamp("2024-01-01") + 60 * SEMAINE) & (x["horizon"] == 3)].iloc[0]
    assert ligne["cible"] == demande[63] and ligne["d_0"] == demande[60]


def test_decoupage_temporel_sans_chevauchement():
    x = prevision.table_apprentissage(mini_etoile(list(range(10, 130))))
    debut = pd.Timestamp("2024-01-01") + 100 * SEMAINE
    app, test = prevision.decouper(x, debut)
    assert app["semaine_cible"].max() < debut <= test["semaine_cible"].min()


def test_mesures_detaillees():
    m = prevision.mesures_detaillees(pd.Series([0, 2, 4, 10]), [1, 2, 2, 13])
    assert m["mae"] == 1.5                                   # (1 + 0 + 2 + 3) / 4
    assert round(m["rmse"], 4) == round((14 / 4) ** 0.5, 4)  # (1 + 0 + 4 + 9) / 4
    assert round(m["mape"], 4) == round((0 + 50 + 30) / 3, 4)   # la semaine à 0 vente est exclue
    assert m["pire_erreur"] == 3
