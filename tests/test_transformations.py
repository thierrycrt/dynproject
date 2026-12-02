"""Tests des transformations sur de petits exemples écrits à la main.

On vérifie les règles métier sur des cas dont on connaît la réponse, sans dépendre des vraies données.
Lancement : pytest
"""
import pandas as pd
import pytest

from dynproject.transformations import (blocs_consecutifs, dernier_mois_complet, filtrer_periode,
                                        marquer_diffusion, semaines_en_diffusion, statut_semaines)

S = pd.Timestamp  # raccourci


def test_une_diffusion_de_2_semaines_donne_2_lignes():
    diff = pd.DataFrame({"code_produit": ["P1"], "date_debut": [S("2026-08-10")], "nb_semaines": [2]})
    r = semaines_en_diffusion(diff)
    assert list(r["semaine"]) == [S("2026-08-10"), S("2026-08-17")]


def test_deux_diffusions_la_meme_semaine_comptent_une_fois():
    diff = pd.DataFrame({"code_produit": ["P1", "P1"], "date_debut": [S("2026-08-10")] * 2,
                         "nb_semaines": [1, 1]})
    assert len(semaines_en_diffusion(diff)) == 1


def test_marquer_diffusion_garde_toutes_les_ventes():
    ventes = pd.DataFrame({"semaine": [S("2026-08-03"), S("2026-08-10"), S("2026-08-10")],
                           "code_produit": ["P1", "P1", "P2"], "qte_vendue": [5, 9, 3]})
    diff = pd.DataFrame({"code_produit": ["P1"], "date_debut": [S("2026-08-10")], "nb_semaines": [1]})
    r = marquer_diffusion(ventes, diff)
    assert len(r) == 3                                  # jointure à gauche : aucune ligne perdue
    assert list(r["diffuse"]) == [False, True, False]   # seul P1 le 10/08 est diffusé


def test_dernier_mois_complet():
    # la semaine du 09/11 est suivie de celle du 16/11 : novembre n'est pas terminé
    assert dernier_mois_complet(S("2026-11-09")) == pd.Period("2026-10", "M")
    # la semaine du 27/10 est suivie de celle du 03/11 : octobre est terminé
    assert dernier_mois_complet(S("2026-10-26")) == pd.Period("2026-10", "M")


def test_filtrer_periode_semaine():
    ventes = pd.DataFrame({"semaine": pd.date_range("2026-01-05", periods=10, freq="7D")})
    v, _ = filtrer_periode(ventes, "semaine", 4)
    assert len(v) == 4 and v["periode"].max() == S("2026-03-09")


def test_filtrer_periode_refuse_une_granularite_inconnue():
    with pytest.raises(ValueError):
        filtrer_periode(pd.DataFrame({"semaine": [S("2026-01-05")]}), "trimestre", 1)


def test_blocs_consecutifs():
    sem = [S("2026-01-05"), S("2026-01-12"), S("2026-03-02")]
    assert blocs_consecutifs(sem) == [[S("2026-01-05"), S("2026-01-12")], [S("2026-03-02")]]


def test_statut_semaines():
    semaines = pd.date_range("2026-01-05", periods=5, freq="7D")
    statuts = statut_semaines(semaines, {S("2026-01-12")}, nb_apres=2)
    assert statuts == ["hors", "diffusee", "apres", "apres", "hors"]
