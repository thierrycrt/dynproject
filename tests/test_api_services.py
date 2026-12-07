"""Tests de la couche service de l'API (api/services.py) : format JSON et cohérence avec le moteur.

Ils lisent la base data/processed/dynamics.db : ignorés si scripts/build_star.py n'a pas été lancé.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # pour importer le dossier api/

from api import schemas as s  # noqa: E402
from api import services  # noqa: E402
from dynproject import config  # noqa: E402
from dynproject.chargement import charger_etoile  # noqa: E402
from dynproject.produit import fiche_produit  # noqa: E402

pytestmark = pytest.mark.skipif(not config.BASE_DONNEES.exists(),
                                reason="base absente : lancer python scripts/build_star.py")


def en_json(modele) -> dict:
    """Ce que reçoit réellement un client : JSON en camelCase."""
    return json.loads(modele.model_dump_json(by_alias=True))


def cles_camel(objet) -> set:
    """Toutes les clés d'un JSON, à toutes les profondeurs."""
    if isinstance(objet, dict):
        return set(objet) | {c for v in objet.values() for c in cles_camel(v)}
    if isinstance(objet, list):
        return {c for v in objet for c in cles_camel(v)}
    return set()


def test_pharmacies():
    ph = services.pharmacies()
    assert [p.code.value for p in ph] == list(config.PHARMACIES)
    assert [p.est_test for p in ph] == [False, False, True]


def test_produits_et_filtre_categorie():
    tous = services.produits("PH01")
    bebe = services.produits("PH01", "bébé")
    assert len(tous) == 150
    assert bebe and all(p.categorie == "Bébé" for p in bebe)


def test_fiche_produit_memes_chiffres_que_le_moteur():
    e = charger_etoile("PH01")
    code = e.produit_le_plus_diffuse()
    moteur = fiche_produit(e, code, 52)
    api = services.fiche_de_produit("PH01", code, 52)
    assert api.kpi.qte_vendue == moteur["kpi"]["qte_vendue"]
    assert api.kpi.ecart_reference_pct == moteur["kpi"]["ecart_reference_%"]
    assert len(api.serie) == 52 and len(api.diffusions) == len(moteur["diffusions"])
    assert sum(sem.qte_vendue for sem in api.serie) == api.kpi.qte_vendue


def test_json_en_camel_case_sans_nan():
    d = en_json(services.fiche_de_produit("PH01", "PARA0019", 52))
    cles = cles_camel(d)
    assert "qteVendue" in cles and "ecartReferencePct" in cles
    assert not [c for c in cles if "_" in c or "%" in c]
    assert "NaN" not in json.dumps(d)
    assert d["serie"][0]["semaine"].count("-") == 2          # date ISO AAAA-MM-JJ


def test_produit_ou_emplacement_inconnu():
    with pytest.raises(services.Introuvable):
        services.fiche_de_produit("PH01", "PARA9999", 52)
    with pytest.raises(services.Introuvable):
        services.fiche_d_emplacement("PH01", "TG99", 52)


def test_fiche_emplacement():
    f = services.fiche_d_emplacement("PH01", "TG10", 52)
    assert f.kpi.nb_produits == len(f.par_produit)
    assert all(d.id_emplacement == "TG10" for d in f.diffusions)


def test_parc_somme_des_ecrans_egale_total_mensuel():
    p = services.parc("PH01", 52, 100.0)
    par_ecran = sum(e.ca_additionnel for e in p.par_emplacement)
    mensuel = sum(g.ca_additionnel for m in p.mensuel for g in m.par_emplacement)
    assert mensuel == pytest.approx(par_ecran, abs=1)


@pytest.mark.skipif(not (services.DOSSIER_PREVISION / "previsions_PH01_Pharmacie_du_Centre.csv").exists(),
                    reason="lancer python scripts/predic_ventes.py --pharmacie PH01")
def test_previsions():
    p = services.previsions("PH01", code_produit="PARA0001")
    assert [l.horizon for l in p.lignes] == [1, 2, 3, 4]
    assert len(p.semaines_cibles) == 4


@pytest.mark.skipif(not (services.DOSSIER_RUPTURE / "risques_rupture_PH01_Pharmacie_du_Centre.csv").exists(),
                    reason="lancer python scripts/risque_rupture.py --pharmacie PH01")
def test_risques_filtres_et_tries():
    r = services.risques_enregistres("PH01", 15, ["probable", "a_surveiller"])
    a15 = [next(h for h in p.horizons if h.jours == 15) for p in r.produits]
    assert all(h.niveau != s.NiveauRisque.faible for h in a15)
    assert [h.proba_rupture for h in a15] == sorted((h.proba_rupture for h in a15), reverse=True)
    c15 = r.compteurs.par_horizon[0]
    assert len(r.produits) == c15.ruptures_probables + c15.a_surveiller


def test_calcul_de_rupture_rapide():
    r = services.calculer_risques("PH02", "simple", 100)
    assert r.produits and r.compteurs.methode_demande == s.MethodeDemande.simple
