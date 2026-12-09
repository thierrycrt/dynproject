# API dynproject : guide pour les développeurs Java et Angular

L'API expose en JSON les chiffres du moteur dynproject : ventes de parapharmacie de 3 pharmacies, effet des
écrans en tête de gondole, prévision de la demande et risque de rupture. Ce sont exactement les chiffres des
pages HTML et de l'interface Streamlit : l'API ne fait aucun calcul de son côté.

> **Données simulées.** Les pharmacies PH01 et PH02 sont des pharmacies « standard » ; **PH03 est une pharmacie
> de test** (chiffres ronds et réguliers) : ne l'affichez pas dans une démo ou une présentation.

## 1. Démarrer l'API en local

```bash
# depuis la racine du projet, dans le .venv
pip install -e ".[api]"
python scripts/build_star.py                     # la base doit exister (une fois)
python scripts/predic_ventes.py --pharmacie PH01 # pour /previsions (facultatif)
python scripts/risque_rupture.py --pharmacie PH01 # pour /ruptures (facultatif)

export DYNPROJECT_API_CLES="$(python -c "import secrets; print(secrets.token_urlsafe(32))")"   # obligatoire (16 caractères min.) ; démo locale : DYNPROJECT_MODE_DEMO=1
uvicorn api.main:app --reload --port 8000
```

| Adresse | Contenu |
|---|---|
| http://localhost:8000/ | Page de lancement des scripts du projet (index.html, voir § 9) |
| http://localhost:8000/docs | Swagger : essayer chaque route (bouton **Authorize** pour la clé) |
| http://localhost:8000/redoc | Documentation en lecture |
| http://localhost:8000/openapi.json | Le contrat, à donner à openapi-generator |

Variables d'environnement :

| Variable | Rôle | Défaut |
|---|---|---|
| `DYNPROJECT_API_CLES` | Clés acceptées, séparées par des virgules (16 caractères min.) | aucune : l'API refuse de démarrer |
| `DYNPROJECT_MODE_DEMO` | `1` : sans clé définie, accepte la clé publique `demo-dynproject` (poste local uniquement) | désactivé |
| `DYNPROJECT_API_SIMULATION` | `1` : autorise le lancement des scripts de `simulation/` (ils réécrivent `data/raw`) | désactivé |
| `DYNPROJECT_API_ORIGINES` | Origines autorisées par CORS | `http://localhost:4200,http://localhost:5500` |
| `DYNPROJECT_DUREE_MAX_SCRIPT` | Durée maximale d'un script lancé par l'API, en secondes | `3600` |

## 2. Conventions

| Sujet | Règle |
|---|---|
| URL de base | `http://localhost:8000/api/v1` (version dans l'URL) |
| Noms JSON | camelCase : `codeProduit`, `qteVendue`, `ecartReferencePct` |
| Dates | ISO 8601 `"2026-11-16"`. Une semaine est désignée par son **lundi** |
| Pourcentages | En points : `ecartReferencePct: 12` signifie +12 % ; les probabilités sont entre 0 et 1 |
| Valeur inconnue | `null` (jamais absente, jamais `NaN`) |
| Montants | Euros TTC, nombres décimaux |
| Erreurs | Format *problem details* (RFC 9457), type `application/problem+json` |

Codes HTTP :

| Code | Quand |
|---|---|
| 200 | Succès |
| 202 | Calcul accepté, à suivre (voir § 6) |
| 401 | Clé API absente ou invalide |
| 404 | Produit, emplacement ou calcul inconnu ; ou résultats pas encore calculés (le `detail` donne la commande à lancer) |
| 422 | Paramètre invalide (pharmacie inconnue, `semaines` hors de 4 à 260...) |

Exemple d'erreur :

```json
{
  "type": "https://dynproject/erreurs/introuvable",
  "title": "Ressource introuvable",
  "status": 404,
  "detail": "Produit inconnu dans PH01 · Pharmacie du Centre : PARA9999"
}
```

## 3. Authentification

Toutes les routes sauf `/api/v1/sante` demandent l'en-tête :

```
X-API-Key: ma-cle-secrete
```

**Attention côté Angular** : une clé placée dans le code d'une application web est lisible par tout
utilisateur du navigateur. C'est acceptable pour une démo locale. En production, il faudra soit une
authentification des utilisateurs (OAuth2 / JWT), soit un serveur intermédiaire (*backend for frontend*) qui
garde la clé et appelle l'API à la place du navigateur. Côté Java (serveur à serveur), la clé reste sur le
serveur : lisez-la dans une variable d'environnement, jamais en dur dans le code.

## 4. Les routes

Toutes sont préfixées par `/api/v1`. `{code_pharmacie}` vaut `PH01`, `PH02` ou `PH03`.

| Méthode | Route | operationId | Réponse |
|---|---|---|---|
| GET | `/sante` | `sante` | `Sante` (sans clé) |
| GET | `/pharmacies` | `lister_pharmacies` | `Pharmacie[]` |
| GET | `/pharmacies/{code_pharmacie}/produits?categorie=` | `lister_produits` | `Produit[]` |
| GET | `/pharmacies/{code_pharmacie}/emplacements` | `lister_emplacements` | `Emplacement[]` |
| GET | `/pharmacies/{code_pharmacie}/produits/{code_produit}/fiche?semaines=52` | `fiche_produit` | `FicheProduit` |
| GET | `/pharmacies/{code_pharmacie}/emplacements/{id_emplacement}/fiche?semaines=52` | `fiche_emplacement` | `FicheEmplacement` |
| GET | `/pharmacies/{code_pharmacie}/parc?semaines=52&coutSemaine=100` | `performance_parc` | `PerformanceParc` |
| GET | `/pharmacies/{code_pharmacie}/previsions?codeProduit=&categorie=` | `lister_previsions` | `Previsions` |
| GET | `/pharmacies/{code_pharmacie}/previsions/evaluation` | `evaluer_previsions` | `EvaluationPrevisions` |
| GET | `/pharmacies/{code_pharmacie}/ruptures?horizon=15&niveaux=probable&niveaux=a_surveiller` | `lister_risques_rupture` | `RisquesRupture` |
| POST | `/pharmacies/{code_pharmacie}/ruptures/calculs` | `lancer_calcul_rupture` | `CalculRupture` (202) |
| GET | `/calculs/{id_calcul}` | `lire_calcul` | `CalculRupture` |
| GET | `/scripts` | `lister_scripts` | `ScriptInfo[]` |
| GET | `/scripts/{dossier}/{nom}/aide` | `aide_script` | `AideScript` |
| POST | `/scripts/{dossier}/{nom}/executions` | `lancer_script` | `Execution` (202) |
| GET | `/executions` | `lister_executions` | `Execution[]` (sans journal) |
| GET | `/executions/{id_execution}` | `lire_execution` | `Execution` |
| POST | `/executions/{id_execution}/arret` | `arreter_execution` | `Execution` |
| GET | `/sorties/{chemin}` | `telecharger_sortie` | le fichier (HTML, CSV, JSON) |

Le détail de chaque champ est dans Swagger (`/docs`) et dans le contrat `openapi.json`.

Quelques précisions métier :

- **`semaines`** : la période analysée se termine à la dernière semaine connue des données (52 = les 12 derniers mois).
- **`reference`** : les ventes qu'on aurait eues **sans écran**, estimées pour les semaines diffusées ;
  `ecartReferencePct` compare les ventes réelles à cette référence (semaines en rupture exclues).
- **`statut`** d'une semaine : `diffusee`, `apres` (les 4 semaines qui suivent une diffusion) ou `hors`.
- **`coutSemaine`** : coût d'une semaine de diffusion d'un produit. Les données n'en contiennent pas : 100 € est une hypothèse.
- **`/previsions`** et **`/ruptures`** lisent les derniers résultats des scripts (lecture immédiate). S'ils n'ont
  jamais été lancés pour cette pharmacie, la réponse est un 404 qui donne la commande à lancer.
- **Niveaux de risque** : `probable` (probabilité ≥ 50 %), `a_surveiller` (≥ 20 %), `faible`. Les produits déjà en
  rupture ne sont pas évalués : ils sont comptés dans `compteurs.rupturesActuelles`.

Extrait de réponse de `GET /api/v1/pharmacies/PH01/produits/PARA0019/fiche` :

```json
{
  "codePharmacie": "PH01",
  "codeProduit": "PARA0019",
  "produit": { "libelle": "Dentifrice gencives", "categorie": "Hygiène bucco-dentaire", "marque": "Elmex",
               "fournisseur": "FRN07", "prixVenteTtc": 7.09 },
  "periode": { "debut": "2025-11-17", "fin": "2026-11-09" },
  "nbSemaines": 52,
  "kpi": { "qteVendue": 92, "caTtc": 650.78, "nbDiffusions": 3, "ecartBrutPct": 25, "ecartReferencePct": 3, "...": "..." },
  "serie": [
    { "semaine": "2025-11-17", "demande": 3, "qteVendue": 3, "ventesPerdues": 0, "stockFin": 13,
      "caTtc": 20.97, "rupture": false, "statut": "hors", "reference": null }
  ],
  "bandes": [ { "debut": "2025-12-22", "fin": "2025-12-22", "ecartPct": 43 } ],
  "diffusions": [
    { "idDiffusion": "D01289", "idEmplacement": "TG07", "emplacement": "TG Hygiène bucco-dentaire",
      "dateDebut": "2025-12-22", "dateFin": "2025-12-28", "nbSemaines": 1, "qteVendue": 2,
      "reference": 1.4, "ecartPct": 43, "rupture": false, "...": "..." }
  ],
  "mois": [ { "mois": "2025-11", "qteVendueTotal": 4, "partiel": true, "...": "..." } ]
}
```

## 5. Générer un client typé (recommandé)

Le contrat OpenAPI décrit toutes les routes et tous les objets : inutile d'écrire les classes à la main.
Récupérez-le depuis l'API qui tourne (`/openapi.json`) ou depuis le fichier versionné
`docs/api/openapi.json` (régénéré par `python -m api.exporter_openapi`).

Avec [openapi-generator](https://openapi-generator.tech) (Java 11+ requis, lancé ici via npm) :

```bash
# Client Java (Spring RestClient, Spring Boot 3.2+)
npx @openapitools/openapi-generator-cli generate -i http://localhost:8000/openapi.json \
  -g java --library restclient -o client-java \
  --additional-properties=groupId=fr.dynproject,artifactId=dynproject-client,apiPackage=fr.dynproject.api,modelPackage=fr.dynproject.modele,useJakartaEe=true,openApiNullable=false

# Client Angular (services injectables + interfaces TypeScript)
npx @openapitools/openapi-generator-cli generate -i http://localhost:8000/openapi.json \
  -g typescript-angular -o src/app/api-dynproject
```

Les noms générés viennent du contrat :

- une classe de service par tag : `ReferentielApi`, `VentesApi`, `PrevisionsApi`, `RupturesApi`, `SystemeApi` en
  Java ; `ReferentielService`, `VentesService`... en Angular ;
- une méthode par `operationId` : `listerPharmacies()`, `ficheProduit(...)`, `lancerCalculRupture(...)` ;
- une classe ou interface par objet : `FicheProduit`, `RisqueProduit`, `CalculRupture`...
- les valeurs fixes deviennent des enums : `CodePharmacie`, `NiveauRisque`, `MethodeDemande`, `StatutCalcul`.

Regénérez le client à chaque nouvelle version du contrat. Les noms et options exacts peuvent varier selon la
version d'openapi-generator : vérifiez avec `openapi-generator-cli config-help -g java` (ou `-g typescript-angular`).

## 6. Les calculs longs (risque de rupture à la demande)

`GET /ruptures` lit le dernier calcul enregistré. Pour un **nouveau** calcul (autre méthode, plus de
simulations), qui peut prendre de quelques secondes à quelques minutes, l'API fonctionne en asynchrone :

1. `POST /api/v1/pharmacies/PH02/ruptures/calculs` avec `{"methode": "simple", "nbSimulations": 1000}`
   → **202 Accepted** tout de suite, avec `idCalcul`, `statut: "en_attente"` et l'en-tête
   `Location: /api/v1/calculs/{id_calcul}`.
2. `GET /api/v1/calculs/{id_calcul}` toutes les 1 à 2 secondes : `statut` passe par `en_cours`, puis `termine`
   (le champ `resultat` contient alors un `RisquesRupture`) ou `echec` (le champ `erreur` dit pourquoi).

`methode` : `simple` (défaut, le plus fiable au backtest) ou `ml` (modèle de prévision, plus lent).
`nbSimulations` : de 100 à 5 000. Les calculs sont gardés en mémoire et perdus au redémarrage de l'API.

## 7. Exemples Java (sans génération de code)

Spring Boot 3.2+ (`RestClient`). Jackson lit les dates ISO en `LocalDate` sans configuration dans Spring Boot.

```java
import java.time.LocalDate;
import java.util.List;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.ProblemDetail;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;

public class DynprojectClient {

    public record Pharmacie(String code, String nom, boolean estTest) {}
    public record Kpi(int qteVendue, double caTtc, int nbDiffusions, Integer ecartReferencePct) {}
    public record Semaine(LocalDate semaine, int qteVendue, Double reference, String statut, boolean rupture) {}
    public record FicheProduit(String codeProduit, Kpi kpi, List<Semaine> serie) {}
    public record DemandeCalcul(String methode, int nbSimulations) {}
    public record Calcul(String idCalcul, String statut, String erreur, Object resultat) {}

    private final RestClient http = RestClient.builder()
            .baseUrl("http://localhost:8000/api/v1")
            .defaultHeader("X-API-Key", System.getenv("DYNPROJECT_API_CLE"))
            .build();

    public List<Pharmacie> pharmacies() {
        return http.get().uri("/pharmacies").retrieve().body(new ParameterizedTypeReference<>() {});
    }

    public FicheProduit ficheProduit(String pharmacie, String produit, int semaines) {
        try {
            return http.get()
                    .uri("/pharmacies/{ph}/produits/{code}/fiche?semaines={n}", pharmacie, produit, semaines)
                    .retrieve().body(FicheProduit.class);
        } catch (HttpClientErrorException e) {          // 401, 404, 422 : corps au format problem details
            ProblemDetail p = e.getResponseBodyAs(ProblemDetail.class);
            throw new IllegalStateException(p != null ? p.getDetail() : e.getMessage(), e);
        }
    }

    /** Lance un calcul de risque de rupture et attend son résultat. */
    public Calcul calculerRuptures(String pharmacie) throws InterruptedException {
        Calcul c = http.post().uri("/pharmacies/{ph}/ruptures/calculs", pharmacie)
                .contentType(MediaType.APPLICATION_JSON)
                .body(new DemandeCalcul("simple", 1000))
                .retrieve().body(Calcul.class);
        while (c.statut().equals("en_attente") || c.statut().equals("en_cours")) {
            Thread.sleep(2000);
            c = http.get().uri("/calculs/{id}", c.idCalcul()).retrieve().body(Calcul.class);
        }
        return c;   // statut "termine" (resultat rempli) ou "echec" (erreur remplie)
    }
}
```

Les records ne déclarent que les champs utiles : Spring Boot configure Jackson pour ignorer les autres.
Hors Spring, `java.net.http.HttpClient` + Jackson (`jackson-datatype-jsr310` pour les dates, et
`FAIL_ON_UNKNOWN_PROPERTIES` désactivé) fonctionne de la même façon.

## 8. Exemples Angular (sans génération de code)

Angular 17+ (composants *standalone*, `HttpClient` et intercepteurs fonctionnels).

`src/environments/environment.ts` :

```ts
export const environment = {
  apiUrl: 'http://localhost:8000/api/v1',
  apiKey: 'demo-dynproject',   // démo locale uniquement : voir § 3
};
```

`src/app/cle-api.interceptor.ts` : ajoute la clé aux seuls appels vers l'API.

```ts
import { HttpInterceptorFn } from '@angular/common/http';
import { environment } from '../environments/environment';

export const cleApiInterceptor: HttpInterceptorFn = (req, next) =>
  req.url.startsWith(environment.apiUrl)
    ? next(req.clone({ setHeaders: { 'X-API-Key': environment.apiKey } }))
    : next(req);
```

`src/app/app.config.ts` :

```ts
import { ApplicationConfig } from '@angular/core';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { cleApiInterceptor } from './cle-api.interceptor';

export const appConfig: ApplicationConfig = {
  providers: [provideHttpClient(withInterceptors([cleApiInterceptor]))],
};
```

`src/app/dynproject.service.ts` :

```ts
import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, switchMap, takeWhile, timer } from 'rxjs';
import { environment } from '../environments/environment';

export type CodePharmacie = 'PH01' | 'PH02' | 'PH03';
export type NiveauRisque = 'probable' | 'a_surveiller' | 'faible';

export interface Pharmacie { code: CodePharmacie; nom: string; estTest: boolean; }
export interface SemaineProduit {
  semaine: string; qteVendue: number; demande: number; reference: number | null;
  statut: 'diffusee' | 'apres' | 'hors'; rupture: boolean;
}
export interface FicheProduit {
  codeProduit: string;
  kpi: { qteVendue: number; caTtc: number; nbDiffusions: number; ecartReferencePct: number | null };
  serie: SemaineProduit[];
}
export interface RisqueHorizon { jours: number; probaRupture: number; niveau: NiveauRisque; }
export interface RisqueProduit {
  codeProduit: string; libelle: string; stockActuel: number; couvertureJours: number | null;
  horizons: RisqueHorizon[];
}
export interface RisquesRupture {
  compteurs: { dateCalcul: string; rupturesActuelles: number };
  produits: RisqueProduit[];
}
export interface CalculRupture {
  idCalcul: string; statut: 'en_attente' | 'en_cours' | 'termine' | 'echec';
  erreur: string | null; resultat: RisquesRupture | null;
}

@Injectable({ providedIn: 'root' })
export class DynprojectService {
  private readonly http = inject(HttpClient);
  private readonly api = environment.apiUrl;

  pharmacies(): Observable<Pharmacie[]> {
    return this.http.get<Pharmacie[]>(`${this.api}/pharmacies`);
  }

  ficheProduit(ph: CodePharmacie, code: string, semaines = 52): Observable<FicheProduit> {
    return this.http.get<FicheProduit>(`${this.api}/pharmacies/${ph}/produits/${code}/fiche`,
      { params: { semaines } });
  }

  risques(ph: CodePharmacie, horizon: 15 | 30 | 60 = 15,
          niveaux: NiveauRisque[] = ['probable', 'a_surveiller']): Observable<RisquesRupture> {
    // un tableau donne ?niveaux=probable&niveaux=a_surveiller, la forme attendue par l'API
    const params = new HttpParams({ fromObject: { horizon, niveaux } });
    return this.http.get<RisquesRupture>(`${this.api}/pharmacies/${ph}/ruptures`, { params });
  }

  /** Lance un calcul puis émet son état toutes les 2 s, jusqu'à « termine » ou « echec » inclus. */
  calculerRisques(ph: CodePharmacie, nbSimulations = 1000): Observable<CalculRupture> {
    return this.http.post<CalculRupture>(`${this.api}/pharmacies/${ph}/ruptures/calculs`,
      { methode: 'simple', nbSimulations }).pipe(
      switchMap(c => timer(0, 2000).pipe(
        switchMap(() => this.http.get<CalculRupture>(`${this.api}/calculs/${c.idCalcul}`)),
        takeWhile(etat => etat.statut === 'en_attente' || etat.statut === 'en_cours', true))));
  }
}
```

Les erreurs arrivent dans `HttpErrorResponse.error`, au format problem details : affichez `error.detail`.

### Sans CORS en développement : le proxy Angular

Au lieu d'appeler `http://localhost:8000` depuis `http://localhost:4200` (deux origines, donc CORS), le serveur
de développement Angular peut relayer les appels. `proxy.conf.json` à la racine du projet Angular :

```json
{ "/api": { "target": "http://localhost:8000", "secure": false } }
```

Lancez `ng serve --proxy-config proxy.conf.json` et utilisez `apiUrl: '/api/v1'`. Pour une démo qui montre
justement l'appel depuis un autre domaine, gardez l'URL complète : l'origine `http://localhost:4200` est
autorisée par défaut.

## 9. Lancer les scripts du projet

La page **http://localhost:8000/** (fichier `api/static/index.html`) lance n'importe quel script des dossiers
`scripts/` et `simulation/` : choisir le script, lire son aide, cliquer sur les options proposées
(`--pharmacie PH02`...) ou les taper, puis **Lancer**. Le journal s'affiche en direct ; les fichiers écrits
dans `out/` (pages HTML, CSV) s'ouvrent depuis la page. La clé API est demandée une fois par onglet.

Les mêmes routes servent à un front Java ou Angular :

1. `GET /api/v1/scripts` : la liste, relue à chaque appel (un nouveau script apparaît tout seul).
2. `POST /api/v1/scripts/scripts/moy_ventes_produit/executions` avec
   `{"arguments": "--pharmacie PH02 --produit PARA0099"}` → **202**, en-tête `Location`.
3. `GET /api/v1/executions/{id_execution}` chaque seconde : `journal` grandit pendant l'exécution, puis
   `statut` vaut `termine` (code retour 0), `echec` ou `interrompu`, et `fichiersProduits` liste les fichiers écrits.
4. `GET /api/v1/sorties/{chemin}` (avec la clé) pour récupérer un fichier produit.

Règles de sécurité appliquées par l'API :

- seuls les `.py` de `scripts/` et `simulation/` peuvent être lancés ; aucun chemin n'est accepté ;
- pas de shell : `--nb 4 ; ls` donne au script les arguments `--nb`, `4`, `;`, `ls` (qu'il refuse) ;
- un script sans `argparse` (comme `build_star.py`) n'accepte aucun argument, et son aide est lue dans sa
  docstring sans le lancer ;
- un seul script à la fois (ils écrivent dans les mêmes fichiers) ; les suivants attendent leur tour ;
- `/sorties` ne donne accès qu'au dossier `out/`.

Lancer des programmes à distance reste sensible : n'exposez pas cette API sur Internet. Les scripts de
`simulation/` régénèrent les données brutes : la page demande une confirmation avant de les lancer.

## 10. Évolution du contrat

- Les routes sont versionnées (`/api/v1`). Ajouter un champ ou une route ne casse pas les clients ;
  renommer ou supprimer un champ passera par `/api/v2`.
- `docs/api/openapi.json` est versionné dans git : un `git diff` sur ce fichier montre ce qui change pour les clients.
