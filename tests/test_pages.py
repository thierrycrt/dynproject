"""Tests des modèles Jinja2 de pages.py."""
import json

import jinja2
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
    """StrictUndefined : oublier de passer les données doit échouer bruyamment.

    Selon l'endroit du modèle, Jinja2 lève UndefinedError, ou TypeError quand la variable passe par tojson.
    """
    with pytest.raises((jinja2.UndefinedError, TypeError)):
        pages.ENV.get_template(modele).render()



@pytest.mark.parametrize("modele", MODELES)
def test_textes_des_donnees_echappes_avant_innerhtml(modele):
    """Les textes venus des données (libellés, campagnes, emplacements) passent par esc() avant innerHTML.

    Sans cela, un libellé comme <img src=x onerror=...> dans un CSV exécuterait du JavaScript à l'ouverture de la page.
    """
    source = (pages.DOSSIER_TEMPLATES / modele).read_text(encoding="utf-8")
    assert "const esc = " in source
    for champ in ("libelle", "campagne", "emplacement"):
        for objet in ("p", "d", "e"):
            assert f"${{{objet}.{champ}}}" not in source, f"{objet}.{champ} inséré sans esc() dans {modele}"


# ---------- Tuile « Couverture produits à risque » ----------
def _selection():
    import pandas as pd
    return pd.DataFrame([{
        "code_produit": "PARA0001", "libelle": "Crème <b>test</b>", "stock_actuel": 9, "en_cours_fournisseur": 24,
        "couverture_jours": 2.0, "proba_rupture_15j": 0.768, "risque_15j": "probable"}])


COMPTEURS = {"date_calcul": "2026-11-16", "ruptures_actuelles": 10,
             "rupture_probable_15j": 1, "a_surveiller_15j": 2}


def test_tuile_affiche_les_donnees(tmp_path):
    html = pages.page_tuile(_selection(), tmp_path / "tuile.html", 15, COMPTEURS).read_text(encoding="utf-8")
    assert "PARA0001 · 76 %" in html                       # proba tronquée, pas arrondie
    assert "16/11/2026" in html and "10 déjà en rupture" in html
    assert pages.COULEURS_RISQUE["probable"] in html
    assert "<b>test</b>" not in html                       # libellé échappé


def test_tuile_vide_affiche_aucune_donnee(tmp_path):
    html = pages.page_tuile(_selection().iloc[0:0], tmp_path / "tuile.html", 15, COMPTEURS).read_text(encoding="utf-8")
    assert "Aucune donnée" in html


def test_tuile_variable_manquante_leve_une_erreur():
    with pytest.raises(jinja2.UndefinedError):
        pages.ENV.get_template("tuile.html.j2").render()


def test_ouvrir_ne_laisse_pas_le_navigateur_ecrire_dans_le_terminal(tmp_path, monkeypatch, capfd):
    """Les journaux du navigateur (ex. Chrome) ne doivent pas apparaître dans le terminal."""
    nav = tmp_path / "navigateur.sh"
    nav.write_text('#!/bin/sh\necho "Device registration failed" >&2\necho "bruit"\n')
    nav.chmod(0o755)
    monkeypatch.setenv("BROWSER", str(nav))
    import webbrowser
    monkeypatch.setattr(webbrowser, "_tryorder", None)        # relit la variable BROWSER
    page = tmp_path / "page.html"
    page.write_text("<p>ok</p>", encoding="utf-8")
    pages.ouvrir(page)
    import time
    time.sleep(0.3)
    sortie, erreur = capfd.readouterr()
    assert "Device registration" not in erreur and "bruit" not in sortie
