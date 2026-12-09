# api/ : API REST (FastAPI)

Expose le moteur `src/dynproject` en JSON pour des fronts externes (Angular, applications Java...).
Comme `app/` (Streamlit), elle ne calcule rien : elle appelle les fonctions du moteur.

```bash
pip install -e ".[api]"
python scripts/build_star.py                 # la base doit exister
export DYNPROJECT_API_CLES="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
#   (ou DYNPROJECT_MODE_DEMO=1 pour la clé publique demo-dynproject, sur un poste local seulement)
uvicorn api.main:app --reload --port 8000
```

- http://localhost:8000/ : page de lancement des scripts du projet (`static/index.html`)
- http://localhost:8000/docs : Swagger

| Fichier | Rôle |
|---|---|
| `main.py` | L'application : routes `/api/v1/...`, CORS, format des erreurs |
| `schemas.py` | Le contrat : objets JSON (camelCase) qui produisent le schéma OpenAPI |
| `services.py` | Appelle le moteur et met ses résultats au format du contrat (testable sans FastAPI) |
| `securite.py` | Clé API dans l'en-tête `X-API-Key` |
| `calculs.py` | Calculs longs en tâche de fond (risque de rupture à la demande) |
| `lanceur.py` | Lance les scripts de `scripts/` et `simulation/` (liste blanche, sans shell) et suit leur journal |
| `static/index.html` | La page de lancement des scripts |
| `reglages.py` | Clés et origines CORS, lues dans les variables d'environnement |
| `exporter_openapi.py` | Écrit `docs/api/openapi.json` : `python -m api.exporter_openapi` |

Documentation pour les équipes Java et Angular : [`docs/api/GUIDE_DEVELOPPEURS.md`](../docs/api/GUIDE_DEVELOPPEURS.md).

Ports de la démo : MLflow 5000 · Streamlit 8501 · API 8000 · front Angular 4200 · front statique 5500.
