"""Garde-fous de sécurité de l'API : clé obligatoire, scripts de simulation, en-têtes HTTP."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # pour importer le dossier api/

from fastapi.testclient import TestClient  # noqa: E402

from api import lanceur, reglages, securite  # noqa: E402
from api.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _sans_cache():
    securite.cles_acceptees.cache_clear()
    yield
    securite.cles_acceptees.cache_clear()


def test_sans_cle_l_api_refuse_de_demarrer(monkeypatch):
    monkeypatch.delenv("DYNPROJECT_API_CLES", raising=False)
    monkeypatch.delenv("DYNPROJECT_MODE_DEMO", raising=False)
    with pytest.raises(reglages.ReglageInvalide):
        reglages.cles_api()
    with pytest.raises(reglages.ReglageInvalide):
        with TestClient(app):              # le démarrage (lifespan) vérifie la clé
            pass


def test_mode_demo_explicite(monkeypatch):
    monkeypatch.delenv("DYNPROJECT_API_CLES", raising=False)
    monkeypatch.setenv("DYNPROJECT_MODE_DEMO", "1")
    assert reglages.cles_api() == [reglages.CLE_DEMO]


def test_cle_trop_courte_refusee(monkeypatch):
    monkeypatch.setenv("DYNPROJECT_API_CLES", "longue-cle-0123456789,court")
    with pytest.raises(reglages.ReglageInvalide):
        reglages.cles_api()


def test_cle_demo_refusee_quand_une_cle_est_definie(monkeypatch):
    monkeypatch.setenv("DYNPROJECT_API_CLES", "longue-cle-0123456789")
    with TestClient(app) as client:
        assert client.get("/api/v1/scripts", headers={"X-API-Key": reglages.CLE_DEMO}).status_code == 401
        r = client.get("/api/v1/scripts", headers={"X-API-Key": "longue-cle-0123456789"})
        assert r.status_code == 200
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"


def test_simulation_seulement_sur_demande(monkeypatch):
    monkeypatch.delenv("DYNPROJECT_API_SIMULATION", raising=False)
    assert not any(x.dossier == "simulation" for x in lanceur.lister())
    with pytest.raises(lanceur.services.Introuvable):
        lanceur.aide("simulation", "attendus_ph03")
    monkeypatch.setenv("DYNPROJECT_API_SIMULATION", "1")
    assert any(x.dossier == "simulation" for x in lanceur.lister())
