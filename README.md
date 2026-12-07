# Dynamics — ventes de parapharmacie et diffusions sur écrans en magasin

Projet d'étude Data Analyse et IA : 5 ans (nov. 2021 → nov. 2026) de ventes et de stocks de
parapharmacie dans **3 pharmacies** (150 produits chacune, sur un catalogue de 200), et mesure de l'effet
des diffusions sur écrans Pulse (**10 têtes de gondole par pharmacie**). Les données sont **simulées**
(voir `simulation/` et `data/raw/3PH_historique5ans/LISEZMOI.md`).

| Code | Pharmacie | Rôle |
|---|---|---|
| PH01 | Pharmacie du Centre | standard |
| PH02 | Pharmacie des Tilleuls | standard |
| PH03 | Pharmacie Test | contrôle : chiffres ronds et réguliers, sert à vérifier les scripts (à exclure des présentations) |

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt    # le projet (importable partout) + pytest et ruff
pip install -e ".[app]"            # facultatif : l'interface Streamlit (app/)
```

Les dépendances sont déclarées une seule fois, dans `pyproject.toml`.

## Utilisation

Tout regénérer en une commande (environ 1 min 30 pour les 3 pharmacies) :

```bash
python scripts/tout.py --rapide                  # les 3 pharmacies
python scripts/tout.py --pharmacie PH01 --ouvrir # une seule pharmacie
```

Ou étape par étape. `build_star.py` construit la base des 3 pharmacies ; chaque script d'analyse
travaille sur **une** pharmacie, choisie avec `--pharmacie` (défaut : PH01) :

```bash
python scripts/build_star.py                                        # 1. sources -> schéma en étoile + 33 contrôles
python scripts/moy_ventes_produit.py --pharmacie PH02 --produit PARA0013 --ouvrir  # 2. fiche d'un produit
python scripts/moy_fiche_emplacement.py --pharmacie PH02 --emplacement TG10 --ouvrir # 3. fiche d'une TG
python scripts/moy_ventes_tgs.py --pharmacie PH02 --ouvrir              # 4. tout le parc d'écrans sur une page
python scripts/predic_ventes.py --pharmacie PH02                        # 5. prévision de la demande (4 semaines)
python scripts/risque_rupture.py --pharmacie PH02                       # 6. risque de rupture à 15 / 30 / 60 jours
python scripts/generer_tuile.py --pharmacie PH02 --ouvrir               # 7. tuile d'accueil
python scripts/backtest_rupture.py --pharmacie PH02                     # (facultatif) fiabilité du risque de rupture
streamlit run app/app.py                                            # interface interactive (pharmacie au choix)
pytest                                                              # tests
ruff check .                                                        # style du code
```

Chaque script affiche son aide avec `-h`. **Chaque fichier produit porte le code et le nom de sa pharmacie** :
`out/ventes_TGs_PH01_Pharmacie_du_Centre.html`, `out/fiche_TG10_PH02_Pharmacie_des_Tilleuls.html`,
`out/prevision/previsions_PH03_Pharmacie_Test.csv`, `out/rupture/risques_rupture_PH01_Pharmacie_du_Centre.csv`...

Pour regénérer les données brutes : `python simulation/generer_3PH_historique5ans.py` (résultat identique à chaque fois) ;
valeurs attendues de PH03 : `python simulation/attendus_ph03.py`.

## Organisation

```
data/raw/v1_original/   données d'origine (100 produits, 13 TG), conservées
data/raw/v1.5/          données v2 (1 pharmacie, 200 produits), source du générateur 3 pharmacies
data/raw/3PH_historique5ans/  les 15 fichiers sources des 3 pharmacies (bronze, jamais modifiés à la main)
data/processed/         schéma en étoile (silver, regénérable, non versionné) :
                          dynamics.db (base SQLite, utilisée par le projet) + copie CSV pour un tableur
out/                    pages HTML (regénérables, non versionnées)
simulation/             fabrication des données (v2, puis 3 pharmacies) et valeurs attendues de PH03
src/dynproject/         le moteur (aucun affichage, que des fonctions)
  config.py               chemins, format des fichiers, règles métier
  chargement.py           lecture / écriture de la base SQLite, objet Etoile (vue d'une pharmacie), requete()
  etl.py                  sources 3 pharmacies -> étoile + contrôles d'intégrité
  diffusions.py           mise au grain « 1 ligne = 1 semaine diffusée »
  reference.py            le contrefactuel : ventes estimées sans écran
  produit.py              indicateurs d'un produit
  emplacement.py          indicateurs d'une TG (réutilise produit.py)
  parc.py                 indicateurs du parc (réutilise emplacement.py)
  pages.py                résultats -> pages HTML (aucun calcul)
  prevision.py            prévision de la demande (variables, découpage, modèle, évaluation)
  rupture.py              risque de rupture (demande, fournisseurs, réappro, simulation Monte-Carlo)
  templates/              modèles Jinja2 (*.html.j2) : mise en page + JavaScript des pages
scripts/                points d'entrée en ligne de commande (tout.py enchaîne tout)
tests/                  tests automatiques (lancés aussi par GitHub Actions à chaque push)
docs/                   cahier des charges de l'interface
app/                    interface Streamlit (app.py)
agent/                  emplacement préparé pour l'agent IA
```

Règle du projet : **un calcul n'existe qu'à un seul endroit**. Les trois pages s'appuient les unes
sur les autres (parc → emplacement → produit) et donnent donc les mêmes chiffres ; des tests le vérifient.

## Modèle de données

Toutes les tables de faits ont une colonne `code_pharmacie`.

| Table | Grain (1 ligne =) |
|---|---|
| `dim_pharmacie` | 1 pharmacie (3) |
| `dim_produit` | 1 produit du catalogue (200) |
| `dim_assortiment` | 1 produit référencé dans 1 pharmacie (3 x 150) |
| `dim_tarif` | 1 prix d'un produit dans une pharmacie, pour une période |
| `dim_fournisseur` | 1 fournisseur (8) |
| `dim_temps` / `dim_date` | 1 semaine (261) / 1 jour d'ouverture (1 566) |
| `dim_emplacement` | 1 tête de gondole d'une pharmacie (3 x 10) |
| `fait_tickets` / `fait_lignes_vente` | 1 ticket de caisse / 1 produit d'un ticket |
| `fait_manquants` | 1 demande non servie (rupture), par jour et par produit |
| `fait_ventes_stock` | 1 produit x 1 semaine x 1 pharmacie (stock et demande reconstruits) |
| `fait_commandes` / `fait_receptions` | 1 ligne de commande fournisseur / 1 ligne reçue (retard, lot) |
| `fait_diffusions` | 1 diffusion (un produit, une tête de gondole, 1 ou 2 semaines) |

## Limites à connaître

- **Données simulées** : il n'y a pas de promotion dans les données 3 pharmacies, seulement des diffusions en
  tête de gondole (environ +45 % de demande). Les ventes en TG ne sont pas marquées : l'effet est retrouvé
  par comparaison à la référence sans écran. Il n'y a plus de vitrine.
- **Rentabilité** : aucun coût d'écran dans les données ; 100 € par semaine-produit est une hypothèse (`config.py`).
- **Ruptures** : une rupture fait baisser `qte_vendue` mais pas `demande` ; les semaines en rupture
  sont exclues des écarts.
- **Risque de rupture** : seuls les produits encore en stock sont évalués. Les produits déjà en rupture
  (stock nul la dernière semaine) ne sont pas un « risque » : ils sont comptés à part
  (`ruptures_actuelles`) et n'apparaissent ni dans `risques_rupture.csv` ni dans la tuile.

## Base de données

`build_star.py` écrit le schéma en étoile dans `data/processed/dynamics.db` (SQLite, avec index sur les clés).
On peut l'interroger en SQL depuis Python :

```python
from dynproject.chargement import requete
requete("""SELECT v.code_pharmacie, p.categorie, SUM(v.ca_ttc) AS ca
           FROM fait_ventes_stock v JOIN dim_produit p USING (code_produit)
           WHERE v.code_pharmacie = :ph
           GROUP BY 1, 2 ORDER BY ca DESC""", ph="PH01")
```

ou avec n'importe quel outil SQLite (DB Browser for SQLite, extension VS Code, `sqlite3` en ligne de commande).

## Risque de rupture : méthode et fiabilité

`risque_rupture.py` simule 5 000 scénarios par produit (demande, retards et pertes fournisseur, règle de
réapprovisionnement déduite de l'historique). Deux prévisions de la demande sont disponibles :
`--methode simple` (défaut : niveau récent x saisonnalité) et `--methode ml` (le modèle de `prevision.py`).

Backtest (`backtest_rupture.py`, 12 dates de sept. 2023 à août 2026, 300 simulations), mesuré sur les
anciennes données v2 (une pharmacie) ; à relancer par pharmacie avec `--pharmacie` :

| Méthode | AUC 15 j | AUC 30 j | AUC 60 j | Prédit / observé à 60 j |
|---|---|---|---|---|
| simple | 0,86 | 0,75 | 0,68 | 18,6 % / 13,6 % |
| ml     | 0,84 | 0,74 | 0,65 | 19,6 % / 13,6 % |

Le modèle ML, meilleur pour prévoir la demande semaine par semaine, n'améliore pas le risque de rupture :
c'est pourquoi `simple` reste la méthode par défaut. À 60 jours, le risque est surestimé d'environ 5 points ;
la cause est à chercher du côté de la simulation de l'approvisionnement, pas de la demande.
