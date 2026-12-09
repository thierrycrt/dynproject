"""Tests du lanceur de scripts de l'API (api/lanceur.py) : liste blanche, arguments, exécution, fichiers produits."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # pour importer le dossier api/

from api import lanceur, services  # noqa: E402
from api import schemas as s  # noqa: E402
from dynproject import config  # noqa: E402


def attendre(e: s.Execution, max_s: float = 120) -> s.Execution:
    fin = time.time() + max_s
    while time.time() < fin:
        e = lanceur.lire(e.id_execution)
        if e.statut not in (s.StatutExecution.en_attente, s.StatutExecution.en_cours):
            return e
        time.sleep(0.2)
    raise TimeoutError(e.id_execution)


def test_liste_des_scripts(monkeypatch):
    monkeypatch.setenv("DYNPROJECT_API_SIMULATION", "1")
    chemins = {x.chemin for x in lanceur.lister()}
    assert {"scripts/tout.py", "scripts/build_star.py", "simulation/attendus_ph03.py"} <= chemins
    build = next(x for x in lanceur.lister() if x.nom == "build_star")
    assert not build.accepte_arguments and build.titre


def test_aide_sans_lancer_un_script_sans_argparse():
    a = lanceur.aide("scripts", "build_star")       # lancer build_star.py -h reconstruirait la base !
    assert not a.accepte_arguments and "n'accepte pas d'arguments" in a.texte


def test_aide_argparse():
    a = lanceur.aide("scripts", "moy_ventes_produit")
    assert a.accepte_arguments and "--pharmacie" in a.texte


@pytest.mark.parametrize("dossier, nom", [("..", "pyproject"), ("scripts", "../tout"), ("scripts", "tout; ls"),
                                          ("src", "dynproject"), ("scripts", "inexistant")])
def test_seuls_les_scripts_de_la_liste_blanche(dossier, nom):
    with pytest.raises(services.Introuvable):
        lanceur.lancer(dossier, nom, s.DemandeExecution())


def test_arguments_refuses():
    with pytest.raises(lanceur.ArgumentsInvalides):
        lanceur.lancer("scripts", "build_star", s.DemandeExecution(arguments="--quoi"))
    with pytest.raises(lanceur.ArgumentsInvalides):
        lanceur.lancer("scripts", "moy_ventes_produit", s.DemandeExecution(arguments='"non fermé'))


def test_pas_de_shell():
    """« ; ls » est passé tel quel au script (qui le refuse), jamais interprété."""
    e = attendre(lanceur.lancer("scripts", "moy_ventes_produit", s.DemandeExecution(arguments="--nb 4 ; ls")))
    assert e.arguments == ["--nb", "4", ";", "ls"]
    assert e.statut == s.StatutExecution.echec and e.code_retour == 2 and "unrecognized arguments" in e.journal


@pytest.mark.skipif(not config.BASE_DONNEES.exists(), reason="base absente : lancer python scripts/build_star.py")
def test_execution_et_fichier_produit():
    e = attendre(lanceur.lancer("scripts", "moy_ventes_produit",
                                s.DemandeExecution(arguments="--pharmacie PH01 --produit PARA0019")))
    assert e.statut == s.StatutExecution.termine, e.journal
    assert "PARA0019" in e.journal
    page = next(f for f in e.fichiers_produits if "PARA0019_PH01" in f.chemin)
    assert lanceur.fichier_de_sortie(page.chemin).stat().st_size == page.taille


@pytest.mark.parametrize("chemin", ["../pyproject.toml", "/etc/passwd", "../src/dynproject/config.py"])
def test_sorties_ne_sortent_pas_de_out(chemin):
    with pytest.raises(services.Introuvable):
        lanceur.fichier_de_sortie(chemin)
