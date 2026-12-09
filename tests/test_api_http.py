"""Tests HTTP de l'API (api/main.py) : routes, clé API, CORS, erreurs, calcul asynchrone.

Ignorés si FastAPI n'est pas installé (pip install -e ".[dev,api]") ou si la base est absente.
"""
import os
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")              # utilisé par TestClient

os.environ.setdefault("DYNPROJECT_API_CLES", "cle-de-test-0123456789")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402
from dynproject import config  # noqa: E402

pytestmark = pytest.mark.skipif(not config.BASE_DONNEES.exists(),
                                reason="base absente : lancer python scripts/build_star.py")
CLE = {"X-API-Key": os.environ["DYNPROJECT_API_CLES"].split(",")[0]}


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_sante_sans_cle(client):
    r = client.get("/api/v1/sante")
    assert r.status_code == 200 and r.json()["statut"] == "ok"


@pytest.mark.parametrize("entetes", [{}, {"X-API-Key": "mauvaise"}])
def test_cle_absente_ou_fausse(client, entetes):
    r = client.get("/api/v1/pharmacies", headers=entetes)
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["status"] == 401


def test_pharmacies(client):
    r = client.get("/api/v1/pharmacies", headers=CLE)
    assert r.status_code == 200
    assert r.json()[0] == {"code": "PH01", "nom": "Pharmacie du Centre", "estTest": False}


def test_fiche_produit(client):
    r = client.get("/api/v1/pharmacies/PH01/produits/PARA0019/fiche", params={"semaines": 26}, headers=CLE)
    assert r.status_code == 200
    d = r.json()
    assert d["codeProduit"] == "PARA0019" and len(d["serie"]) == 26
    assert "ecartReferencePct" in d["kpi"]


def test_erreurs_404_et_422(client):
    assert client.get("/api/v1/pharmacies/PH01/produits/PARA9999/fiche", headers=CLE).status_code == 404
    assert client.get("/api/v1/pharmacies/PH09/produits", headers=CLE).status_code == 422
    r = client.get("/api/v1/pharmacies/PH01/parc", params={"semaines": 1000}, headers=CLE)
    assert r.status_code == 422 and "semaines" in r.json()["detail"]


def test_cors_autorise_le_front_angular(client):
    r = client.options("/api/v1/pharmacies", headers={
        "Origin": "http://localhost:4200", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-API-Key"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:4200"


def test_cors_refuse_une_autre_origine(client):
    r = client.get("/api/v1/sante", headers={"Origin": "http://site-inconnu.example"})
    assert "access-control-allow-origin" not in r.headers


def test_calcul_asynchrone(client):
    r = client.post("/api/v1/pharmacies/PH02/ruptures/calculs", json={"methode": "simple", "nbSimulations": 100},
                    headers=CLE)
    assert r.status_code == 202
    url = r.headers["location"]
    for _ in range(120):
        etat = client.get(url, headers=CLE).json()
        if etat["statut"] in ("termine", "echec"):
            break
        time.sleep(0.5)
    assert etat["statut"] == "termine", etat.get("erreur")
    assert etat["resultat"]["produits"]


def test_contrat_openapi(client):
    schema = client.get("/openapi.json").json()
    ids = {op["operationId"] for chemin in schema["paths"].values() for op in chemin.values()}
    assert {"lister_pharmacies", "fiche_produit", "lancer_calcul_rupture"} <= ids
    assert "APIKeyHeader" in schema["components"]["securitySchemes"]


def test_page_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "<title>dynproject" in r.text and 'const API = "/api/v1"' in r.text


def test_lancer_un_script_et_recuperer_sa_page(client):
    assert client.get("/api/v1/scripts").status_code == 401
    assert any(x["chemin"] == "scripts/tout.py" for x in client.get("/api/v1/scripts", headers=CLE).json())
    r = client.post("/api/v1/scripts/scripts/moy_ventes_produit/executions", headers=CLE,
                    json={"arguments": "--pharmacie PH01 --produit PARA0019"})
    assert r.status_code == 202
    for _ in range(240):
        e = client.get(r.headers["location"], headers=CLE).json()
        if e["statut"] not in ("en_attente", "en_cours"):
            break
        time.sleep(0.5)
    assert e["statut"] == "termine", e["journal"]
    url = next(f["url"] for f in e["fichiersProduits"] if f["chemin"].endswith(".html"))
    assert client.get(url).status_code == 401
    assert client.get(url, headers=CLE).text.lstrip().lower().startswith("<!doctype html")


def test_script_refuse(client):
    r = client.post("/api/v1/scripts/scripts/build_star/executions", headers=CLE, json={"arguments": "--x"})
    assert r.status_code == 422
    assert client.get("/api/v1/sorties/../pyproject.toml", headers=CLE).status_code == 404
