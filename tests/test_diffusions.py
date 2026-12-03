"""Tests des règles de base sur de petits exemples écrits à la main (aucune vraie donnée).

On vérifie chaque règle sur un cas dont on connaît la réponse. Lancement : pytest
"""
import pandas as pd

from dynproject.diffusions import blocs_consecutifs, semaines_en_diffusion, statut_semaines
from dynproject.reference import reference_sans_ecran

S = pd.Timestamp


def test_une_diffusion_de_2_semaines_donne_2_lignes():
    diff = pd.DataFrame({"code_produit": ["P1"], "date_debut": [S("2026-08-10")], "nb_semaines": [2]})
    assert list(semaines_en_diffusion(diff)["semaine"]) == [S("2026-08-10"), S("2026-08-17")]


def test_un_produit_sur_deux_emplacements_la_meme_semaine_compte_une_fois():
    diff = pd.DataFrame({"code_produit": ["P1", "P1"], "date_debut": [S("2026-08-10")] * 2,
                         "nb_semaines": [1, 1], "id_diffusion": ["D1", "D2"]})
    r = semaines_en_diffusion(diff, avec_id=True)
    assert len(r) == 1 and r["id_diffusion"].iat[0] == "D1"


def test_blocs_consecutifs():
    sem = [S("2026-01-05"), S("2026-01-12"), S("2026-03-02")]
    assert blocs_consecutifs(sem) == [[S("2026-01-05"), S("2026-01-12")], [S("2026-03-02")]]


def test_statut_semaines():
    semaines = pd.date_range("2026-01-05", periods=5, freq="7D")
    assert statut_semaines(semaines, {S("2026-01-12")}, nb_apres=2) == ["hors", "diffusee", "apres", "apres", "hors"]


def test_reference_reprend_l_an_dernier_recale_sur_le_niveau_actuel():
    """Demande constante à 10 l'an dernier, 20 cette année : la référence doit valoir 20."""
    semaines = pd.date_range("2025-01-06", periods=60, freq="7D")
    demande = [10] * 52 + [20] * 8
    histo = pd.DataFrame({"demande": demande}, index=semaines)
    assert reference_sans_ecran(histo, [semaines[57]]) == [20.0]
