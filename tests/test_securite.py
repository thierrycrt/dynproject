"""Garde-fous de sécurité : noms de fichiers et options des scripts."""
import argparse

import pytest

from dynproject import config
from dynproject.chargement import Etoile, _nom_de_fichier, nombre_simulations


@pytest.mark.parametrize("nom, attendu", [
    ("Pharmacie du Centre", "Pharmacie_du_Centre"),
    ("Pharmacie de l'Église", "Pharmacie_de_l_Église"),
    ("../../etc/passwd", "etc_passwd"),
    ("a/b\\c", "a_b_c"),
    ("..", "sans_nom"),
])
def test_nom_de_fichier_sans_separateur(nom, attendu):
    assert _nom_de_fichier(nom) == attendu


def test_suffixe_ne_sort_pas_du_dossier():
    e = Etoile(ventes=None, diffusions=None, produits=None, emplacements=None,
               pharmacie="PH01", nom_pharmacie="../../hors du projet")
    assert "/" not in e.suffixe and ".." not in e.suffixe


def test_nombre_simulations_borne():
    assert nombre_simulations("5000") == 5000
    for texte in ["abc", str(config.SIMULATIONS_MIN - 1), str(config.SIMULATIONS_MAX + 1), "100000000"]:
        with pytest.raises(argparse.ArgumentTypeError):
            nombre_simulations(texte)
