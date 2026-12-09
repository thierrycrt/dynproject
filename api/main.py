"""API REST de dynproject : les chiffres du moteur (src/dynproject) en JSON, pour des fronts externes.

Lancement (depuis la racine du projet, dans le .venv) :
  pip install -e ".[api]"
  export DYNPROJECT_API_CLES=...   (obligatoire ; ou DYNPROJECT_MODE_DEMO=1 en local, voir reglages.py)
  uvicorn api.main:app --reload --port 8000

Puis : http://localhost:8000/docs (Swagger, pour essayer)   http://localhost:8000/redoc (lecture)
       http://localhost:8000/openapi.json (contrat, pour générer les clients Java / Angular)

L'API ne calcule rien elle-même : elle appelle les mêmes fonctions que les pages HTML et Streamlit.
"""
import pathlib
import sys
from contextlib import asynccontextmanager
from typing import Annotated

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from dynproject import config

from . import calculs, lanceur, reglages, services
from . import schemas as s
from .securite import ENTETE, cles_acceptees, verifier_cle

VERSION = "1.0.0"
PREFIXE = "/api/v1"

DESCRIPTION = f"""
Ventes de parapharmacie, effet des écrans en tête de gondole, prévision de la demande et risque de rupture,
pour 3 pharmacies (PH01, PH02 ; **PH03 est la pharmacie test**, à exclure des présentations).

**Authentification** : en-tête `{ENTETE}` sur toutes les routes sauf `/api/v1/sante`.

**Conventions** : JSON en camelCase · dates ISO 8601 (`2026-11-16`, toujours un lundi pour une semaine) ·
pourcentages en points (`ecartReferencePct: 12` = +12 %) · valeur inconnue = `null` ·
erreurs au format *problem details* (RFC 9457).

**Données simulées** : les résultats sont ceux d'un jeu de données d'étude, pas de pharmacies réelles.
"""

# Noms de tags sans accents : ils deviennent des noms de classes dans les clients générés
# (ReferentielService en Angular, ReferentielApi en Java).
TAGS = [
    {"name": "Systeme", "description": "État de l'API"},
    {"name": "Referentiel", "description": "Pharmacies, produits et emplacements (têtes de gondole)"},
    {"name": "Ventes", "description": "Fiches produit et emplacement, performance du parc d'écrans"},
    {"name": "Previsions", "description": "Demande prévue des 4 prochaines semaines (scripts/predic_ventes.py)"},
    {"name": "Ruptures", "description": "Risque de rupture à 15 / 30 / 60 jours (simulation Monte-Carlo)"},
    {"name": "Scripts", "description": "Lancer les scripts du projet (scripts/, simulation/) et récupérer leurs "
                                       "fichiers. Page de lancement : `/` (index.html)"},
]

ERREURS = {401: {"model": s.Probleme, "description": "Clé API absente ou invalide"},
           404: {"model": s.Probleme, "description": "Ressource ou résultats introuvables"},
           422: {"model": s.Probleme, "description": "Paramètre invalide"}}



@asynccontextmanager
async def _demarrage(_: FastAPI):
    cles_acceptees()      # sans clé API valable, l'API refuse de démarrer (reglages.ReglageInvalide)
    yield


app = FastAPI(
    lifespan=_demarrage,
    title="API dynproject", version=VERSION, description=DESCRIPTION, openapi_tags=TAGS,
    # operationId = nom de la fonction Python : les clients générés auront des méthodes lisibles
    # (listerPharmacies, ficheProduit...) au lieu de noms fabriqués à partir de l'URL.
    generate_unique_id_function=lambda route: route.name,
)
app.add_middleware(
    CORSMiddleware, allow_origins=reglages.origines_cors(), allow_credentials=False,
    allow_methods=["GET", "POST"], allow_headers=[ENTETE, "Content-Type"], expose_headers=["Location"],
)

ENTETES_SECURITE = {
    "X-Content-Type-Options": "nosniff",        # le navigateur respecte le type annoncé (pas de « devinette »)
    "X-Frame-Options": "DENY",                  # les pages de l'API ne peuvent pas être affichées dans un cadre
    "Referrer-Policy": "no-referrer",
}


@app.middleware("http")
async def _entetes_securite(request: Request, call_next):
    reponse = await call_next(request)
    for nom, valeur in ENTETES_SECURITE.items():
        reponse.headers.setdefault(nom, valeur)
    return reponse


# ---------- Erreurs : toujours au format problem details ----------
def _probleme(statut: int, titre: str, detail: str, type_: str, entetes: dict | None = None) -> JSONResponse:
    corps = s.Probleme(type=f"https://dynproject/erreurs/{type_}", title=titre, status=statut, detail=detail)
    return JSONResponse(corps.model_dump(by_alias=True), status_code=statut,
                        media_type="application/problem+json", headers=entetes)


@app.exception_handler(services.Introuvable)
async def _introuvable(_: Request, err: services.Introuvable):
    return _probleme(404, "Ressource introuvable", str(err.args[0] if err.args else err), "introuvable")


@app.exception_handler(services.ResultatsAbsents)
async def _absents(_: Request, err: services.ResultatsAbsents):
    return _probleme(404, "Résultats pas encore calculés", str(err), "resultats-absents")


@app.exception_handler(lanceur.ArgumentsInvalides)
async def _arguments(_: Request, err: lanceur.ArgumentsInvalides):
    return _probleme(422, "Arguments refusés", str(err), "arguments-invalides")


@app.exception_handler(RequestValidationError)
async def _invalide(_: Request, err: RequestValidationError):
    detail = " ; ".join(f"{'.'.join(str(x) for x in e['loc'][1:]) or e['loc'][0]} : {e['msg']}"
                        for e in err.errors())
    return _probleme(422, "Paramètre invalide", detail, "parametre-invalide")


@app.exception_handler(StarletteHTTPException)
async def _http(_: Request, err: StarletteHTTPException):
    titres = {401: "Non authentifié", 404: "Ressource introuvable", 405: "Méthode non autorisée"}
    return _probleme(err.status_code, titres.get(err.status_code, "Erreur"), str(err.detail),
                     "non-authentifie" if err.status_code == 401 else f"http-{err.status_code}",
                     getattr(err, "headers", None))


# ---------- Paramètres communs ----------
Pharmacie = Annotated[s.CodePharmacie, Path(description="Code de la pharmacie")]
NbSemaines = Annotated[int, Query(ge=4, le=260, description="Nombre de semaines analysées, jusqu'à la dernière "
                                                              "semaine connue (52 = 12 derniers mois)")]

CoutSemaine = Annotated[float, Query(alias="coutSemaine", gt=0,
                                     description="Coût d'une semaine de diffusion d'un produit, en € (hypothèse)")]
DEFAUT_COUT = config.COUT_SEMAINE_DIFFUSION

publique = APIRouter(prefix=PREFIXE)
protegee = APIRouter(prefix=PREFIXE, dependencies=[Depends(verifier_cle)], responses=ERREURS)


PAGE_ACCUEIL = pathlib.Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", include_in_schema=False)
def accueil():
    """La page de lancement des scripts (index.html). Elle ne contient aucune donnée : la clé est demandée."""
    return FileResponse(PAGE_ACCUEIL, media_type="text/html")


@publique.get("/sante", tags=["Systeme"], response_model=s.Sante, summary="État de l'API (sans clé)")
def sante():
    return s.Sante(statut="ok", version=VERSION, base_disponible=services.base_disponible())


# ---------- Référentiel ----------
@protegee.get("/pharmacies", tags=["Referentiel"], response_model=list[s.Pharmacie], summary="Les pharmacies")
def lister_pharmacies():
    return services.pharmacies()


@protegee.get("/pharmacies/{code_pharmacie}/produits", tags=["Referentiel"], response_model=list[s.Produit],
              summary="Les produits de l'assortiment d'une pharmacie")
def lister_produits(code_pharmacie: Pharmacie,
                    categorie: Annotated[str | None, Query(description="Filtre, ex. « Bébé »")] = None):
    return services.produits(code_pharmacie.value, categorie)


@protegee.get("/pharmacies/{code_pharmacie}/emplacements", tags=["Referentiel"],
              response_model=list[s.Emplacement], summary="Les têtes de gondole d'une pharmacie")
def lister_emplacements(code_pharmacie: Pharmacie):
    return services.emplacements(code_pharmacie.value)


# ---------- Ventes et écrans ----------
@protegee.get("/pharmacies/{code_pharmacie}/produits/{code_produit}/fiche", tags=["Ventes"],
              response_model=s.FicheProduit, summary="Fiche d'un produit : ventes, diffusions, effet des écrans")
def fiche_produit(code_pharmacie: Pharmacie,
                  code_produit: Annotated[str, Path(examples=["PARA0019"])],
                  semaines: NbSemaines = 52):
    return services.fiche_de_produit(code_pharmacie.value, code_produit, semaines)


@protegee.get("/pharmacies/{code_pharmacie}/emplacements/{id_emplacement}/fiche", tags=["Ventes"],
              response_model=s.FicheEmplacement, summary="Fiche d'une tête de gondole : produits diffusés, gain")
def fiche_emplacement(code_pharmacie: Pharmacie,
                      id_emplacement: Annotated[str, Path(examples=["TG10"])],
                      semaines: NbSemaines = 52):
    return services.fiche_d_emplacement(code_pharmacie.value, id_emplacement, semaines)


@protegee.get("/pharmacies/{code_pharmacie}/parc", tags=["Ventes"], response_model=s.PerformanceParc,
              summary="Performance de tout le parc d'écrans (CA additionnel, rentabilité)")
def performance_parc(code_pharmacie: Pharmacie, semaines: NbSemaines = 52, cout_semaine: CoutSemaine = DEFAUT_COUT):
    return services.parc(code_pharmacie.value, semaines, cout_semaine)


# ---------- Prévisions ----------
@protegee.get("/pharmacies/{code_pharmacie}/previsions", tags=["Previsions"], response_model=s.Previsions,
              summary="Demande prévue des 4 prochaines semaines, par produit")
def lister_previsions(code_pharmacie: Pharmacie,
                      code_produit: Annotated[str | None, Query(alias="codeProduit")] = None,
                      categorie: str | None = None):
    return services.previsions(code_pharmacie.value, code_produit, categorie)


@protegee.get("/pharmacies/{code_pharmacie}/previsions/evaluation", tags=["Previsions"],
              response_model=s.EvaluationPrevisions,
              summary="Fiabilité du modèle comparée aux méthodes simples (MAE, WAPE, biais)")
def evaluer_previsions(code_pharmacie: Pharmacie):
    return services.evaluation_previsions(code_pharmacie.value)


# ---------- Ruptures ----------
@protegee.get("/pharmacies/{code_pharmacie}/ruptures", tags=["Ruptures"], response_model=s.RisquesRupture,
              summary="Derniers risques de rupture calculés (lecture immédiate)")
def lister_risques_rupture(
        code_pharmacie: Pharmacie,
        horizon: Annotated[s.Horizon, Query(description="Horizon de tri et de filtre, en jours")] = s.Horizon.j15,
        niveaux: Annotated[list[s.NiveauRisque] | None, Query(
            description="Niveaux gardés à cet horizon (répéter le paramètre). Absent : tous")] = None):
    return services.risques_enregistres(code_pharmacie.value, int(horizon), [n.value for n in niveaux or []])


@protegee.post("/pharmacies/{code_pharmacie}/ruptures/calculs", tags=["Ruptures"], response_model=s.CalculRupture,
               status_code=status.HTTP_202_ACCEPTED,
               summary="Lancer un nouveau calcul (asynchrone : suivre l'URL de l'en-tête Location)")
def lancer_calcul_rupture(code_pharmacie: Pharmacie,
                          demande: s.DemandeCalculRupture, response: Response):
    c = calculs.lancer(code_pharmacie.value, demande)
    response.headers["Location"] = f"{PREFIXE}/calculs/{c.id_calcul}"
    return c


@protegee.get("/calculs/{id_calcul}", tags=["Ruptures"], response_model=s.CalculRupture,
              summary="État d'un calcul ; le résultat est présent quand statut = termine")
def lire_calcul(id_calcul: str):
    return calculs.lire(id_calcul)


# ---------- Scripts ----------
@protegee.get("/scripts", tags=["Scripts"], response_model=list[s.ScriptInfo],
              summary="Les scripts qu'on peut lancer (scripts/ et simulation/)")
def lister_scripts():
    return lanceur.lister()


@protegee.get("/scripts/{dossier}/{nom}/aide", tags=["Scripts"], response_model=s.AideScript,
              summary="L'aide d'un script (python script.py -h)")
def aide_script(dossier: Annotated[str, Path(examples=["scripts"])],
                nom: Annotated[str, Path(examples=["moy_ventes_produit"])]):
    return lanceur.aide(dossier, nom)


@protegee.post("/scripts/{dossier}/{nom}/executions", tags=["Scripts"], response_model=s.Execution,
               status_code=status.HTTP_202_ACCEPTED,
               summary="Lancer un script (asynchrone : suivre l'URL de l'en-tête Location)")
def lancer_script(dossier: Annotated[str, Path(examples=["scripts"])],
                  nom: Annotated[str, Path(examples=["moy_ventes_produit"])],
                  demande: s.DemandeExecution, response: Response):
    e = lanceur.lancer(dossier, nom, demande)
    response.headers["Location"] = f"{PREFIXE}/executions/{e.id_execution}"
    return e


@protegee.get("/executions", tags=["Scripts"], response_model=list[s.Execution],
              summary="Les dernières exécutions, la plus récente d'abord (sans journal)")
def lister_executions():
    return lanceur.historique()


@protegee.get("/executions/{id_execution}", tags=["Scripts"], response_model=s.Execution,
              summary="État et journal d'une exécution")
def lire_execution(id_execution: str):
    return lanceur.lire(id_execution)


@protegee.post("/executions/{id_execution}/arret", tags=["Scripts"], response_model=s.Execution,
               summary="Arrêter une exécution en cours ou en attente")
def arreter_execution(id_execution: str):
    return lanceur.arreter(id_execution)


@protegee.get("/sorties/{chemin:path}", tags=["Scripts"], response_class=FileResponse,
              summary="Télécharger un fichier produit dans out/ (page HTML, CSV, JSON)",
              responses={200: {"description": "Le fichier", "content": {"application/octet-stream": {}}}})
def telecharger_sortie(chemin: str):
    fichier = lanceur.fichier_de_sortie(chemin)
    # attachment : le fichier est téléchargé, jamais affiché directement sous l'origine de l'API
    return FileResponse(fichier, filename=fichier.name, content_disposition_type="attachment")


app.include_router(publique)
app.include_router(protegee)
