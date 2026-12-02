# Dynamics — ventes de parapharmacie et diffusions en magasin

Projet d'étude Data Analyse et IA : historique de ventes et de stocks de 100 produits de
parapharmacie sur 5 ans (nov. 2021 → nov. 2026), et mesure de l'effet des diffusions sur
écran (têtes de gondole, vitrine).

## Installation

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .          # rend le paquet `dynproject` importable partout (scripts, app, agent)
```

## Utilisation

```powershell
py scripts/build_star.py                                   # 1. brut -> schéma en étoile (+ contrôles)
py scripts/analyse_diffusion.py                            # 2. synthèse avec / sans diffusion, 52 semaines
py scripts/ventes_periode.py --affichage mois              # 3. ventes mensuelles, barres empilées
py scripts/ventes_periode.py --affichage semaine --produits PARA0013 PARA0081
py scripts/ventes_produit.py --produit PARA0013 --ouvrir   # 4. fiche produit HTML interactive
py scripts/ventes_produit.py --produits PARA0013 PARA0024 PARA0081 PARA0085   #    une fiche par produit
pytest                                                     # tests
```

Chaque script affiche son aide avec `-h`. Les résultats sont écrits dans `out/`.

## Organisation

```
data/raw/            bronze : données brutes, jamais modifiées
data/processed/      silver : schéma en étoile (regénérable, non versionné)
out/                 gold   : CSV d'analyse et graphiques (regénérables, non versionnés)
src/dynproject/      le moteur : aucune sortie écran, que des fonctions réutilisables
  config.py            chemins et règles métier (ex. 4 semaines « après diffusion »)
  etl.py               construction et contrôles du schéma en étoile
  chargement.py        lecture / écriture des tables
  transformations.py   mise au même grain, marquage des semaines diffusées, périodes
  indicateurs.py       calculs métier : avec / sans diffusion, référence sans écran
  graphiques.py        graphiques PNG et page HTML interactive
  templates/           modèle de la page HTML
scripts/             points d'entrée en ligne de commande (argparse + appels au moteur)
tests/               tests automatiques (pytest)
app/                 interface Streamlit (à venir)
agent/               agent IA (à venir)
docs/                cahier des charges, notes
```

Règle du projet : **un calcul métier n'existe qu'à un seul endroit** (`src/dynproject`).
Les scripts, l'interface et l'agent appellent les mêmes fonctions, donc donnent les mêmes chiffres.

## Modèle de données

| Table | Grain (1 ligne =) |
|---|---|
| `dim_produit` | 1 produit (100) |
| `dim_fournisseur` | 1 fournisseur (8) |
| `dim_temps` | 1 semaine (261) |
| `dim_emplacement` | 1 emplacement : 13 têtes de gondole + 1 vitrine |
| `fait_ventes_stock` | 1 produit x 1 semaine (26 100) |
| `fait_commandes` | 1 commande fournisseur |
| `fait_receptions` | 1 réception |
| `fait_diffusions` | 1 diffusion (749 TG + 2 vitrine) |

## Points d'attention pour l'analyse

- **Saisonnalité** : comparer « semaines diffusées vs autres semaines » mélange l'effet de l'écran
  et celui de la saison. La « référence sans écran » (`indicateurs.reference_sans_ecran`) corrige
  en partie ce biais à partir de l'année précédente.
- **Promo** : dans ces données, 100 % des semaines diffusées sont en promo et 0 % des autres.
  L'effet de l'écran et celui de la promo ne peuvent pas être séparés.
- **Ruptures** : une rupture fait baisser `qte_vendue` mais pas `demande`. Utiliser `demande`
  pour estimer un potentiel de vente ou entraîner un modèle de prévision.
