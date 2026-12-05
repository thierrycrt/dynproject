# Dynamics — ventes de parapharmacie et diffusions sur écrans en magasin

Projet d'étude Data Analyse et IA : 5 ans (nov. 2021 → nov. 2026) de ventes et de stocks de
**200 produits** de parapharmacie, et mesure de l'effet des diffusions sur écrans Pulse
(**8 têtes de gondole + 1 vitrine**). Les données sont **simulées** (voir `simulation/`).

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                   # rend le paquet dynproject importable partout
```

## Utilisation (dans l'ordre)

```bash
python scripts/build_star.py                              # 1. brut -> schéma en étoile + 12 contrôles
python scripts/ventes_produit.py --produit PARA0013 --ouvrir   # 2. fiche d'un produit
python scripts/fiche_emplacement.py --emplacement TG10 --ouvrir # 3. fiche d'une tête de gondole
python scripts/ventes_tgs.py --ouvrir                     # 4. tout le parc d'écrans sur une page
python scripts/predic_ventes.py                           # 5. prévision de la demande des 4 prochaines semaines
python scripts/risque_rupture.py                          # 6. risque de rupture à 15 / 30 / 60 jours
python scripts/generer_tuile.py --ouvrir                  # 7. tuile d'accueil (out/tuile_couverture.html)
python scripts/backtest_rupture.py                        # (facultatif) fiabilité du risque de rupture
pytest                                                    # tests
```

Chaque script affiche son aide avec `-h`. Les pages HTML sont écrites dans `out/`, les prévisions dans `out/prevision/`,
le risque de rupture dans `out/rupture/`.
Pour regénérer les données brutes v2 : `python simulation/generer_donnees_v2.py` (résultat identique à chaque fois).

## Organisation

```
data/raw/v1_original/   données d'origine (100 produits, 13 TG), conservées
data/raw/               données v2 utilisées (bronze, jamais modifiées à la main)
data/processed/         schéma en étoile (silver, regénérable, non versionné)
out/                    pages HTML (regénérables, non versionnées)
simulation/             fabrication des données v2 à partir de la v1
src/dynproject/         le moteur (aucun affichage, que des fonctions)
  config.py               chemins, format des fichiers, règles métier
  chargement.py           lecture des tables, objet Etoile
  etl.py                  brut -> étoile + contrôles d'intégrité
  diffusions.py           mise au grain « 1 ligne = 1 semaine diffusée »
  reference.py            le contrefactuel : ventes estimées sans écran
  produit.py              indicateurs d'un produit
  emplacement.py          indicateurs d'une TG (réutilise produit.py)
  parc.py                 indicateurs du parc (réutilise emplacement.py)
  pages.py                résultats -> pages HTML (aucun calcul)
  prevision.py            prévision de la demande (variables, découpage, modèle, évaluation)
  rupture.py              risque de rupture (demande, fournisseurs, réappro, simulation Monte-Carlo)
  templates/              modèles Jinja2 (*.html.j2) : mise en page + JavaScript des pages
scripts/                points d'entrée en ligne de commande
tests/                  tests automatiques
docs/                   cahier des charges de l'interface
app/  agent/            emplacements préparés pour l'interface et l'agent IA
```

Règle du projet : **un calcul n'existe qu'à un seul endroit**. Les trois pages s'appuient les unes
sur les autres (parc → emplacement → produit) et donnent donc les mêmes chiffres ; des tests le vérifient.

## Modèle de données

| Table | Grain (1 ligne =) |
|---|---|
| `dim_produit` | 1 produit (200) |
| `dim_fournisseur` | 1 fournisseur (8) |
| `dim_temps` | 1 semaine (261) |
| `dim_emplacement` | 1 emplacement : 8 têtes de gondole + 1 vitrine |
| `fait_ventes_stock` | 1 produit x 1 semaine (52 200) |
| `fait_commandes` | 1 commande fournisseur |
| `fait_receptions` | 1 commande reçue |
| `fait_diffusions` | 1 diffusion (un produit, un emplacement, 1 ou 2 semaines) |

## Limites à connaître

- **Données simulées** : les diffusions ont été posées sur les semaines de promo. Dans les 8 catégories
  avec TG, promo et diffusion sont donc confondues : les gains mesurent « promo + écran ».
  Les 5 catégories sans TG ont des promos sans écran : c'est la piste pour séparer les deux effets.
- **Rentabilité** : aucun coût d'écran dans les données ; 100 € par semaine-produit est une hypothèse (`config.py`).
- **Ruptures** : une rupture fait baisser `qte_vendue` mais pas `demande` ; les semaines en rupture
  sont exclues des écarts.
- **Risque de rupture** : seuls les produits encore en stock sont évalués. Les produits déjà en rupture
  (stock nul la dernière semaine) ne sont pas un « risque » : ils sont comptés à part
  (`ruptures_actuelles`) et n'apparaissent ni dans `risques_rupture.csv` ni dans la tuile.
