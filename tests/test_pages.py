"""Tests des modèles Jinja2 de pages.py."""
import json

import pytest

from dynproject import pages

MODELES = ["fiche_produit.html.j2", "fiche_emplacement.html.j2", "ventes_tgs.html.j2"]


@pytest.mark.parametrize("modele", MODELES)
def test_donnees_injectees_et_relues(modele):
    """Les données passées au modèle se retrouvent à l'identique dans la page (ordre des clés compris)."""
    donnees = {"z": 1, "a": [1.5, None], "texte": "Crème « bébé » été"}
    html = pages.ENV.get_template(modele).render(donnees=donnees)
    debut = html.index("const D = ") + len("const D = ")
    relu, _ = json.JSONDecoder().raw_decode(html[debut:])
    assert relu == donnees
    assert list(relu) == ["z", "a", "texte"]
    assert "__DONNEES__" not in html


@pytest.mark.parametrize("modele", MODELES)
def test_balise_script_dans_les_donnees_ne_casse_pas_la_page(modele):
    """Un libellé contenant </script> ne doit pas fermer la balise <script> de la page."""
    html = pages.ENV.get_template(modele).render(donnees={"libelle": "</script><b>piège</b>"})
    assert "</script><b>" not in html


@pytest.mark.parametrize("modele", MODELES)
def test_variable_manquante_leve_une_erreur(modele):
    """StrictUndefined : oublier de passer les données doit échouer bruyamment."""
    with pytest.raises(Exception):
        pages.ENV.get_template(modele).render()
