# 3PH_historique5ans – 3 pharmacies, 5 ans de ventes et de stock (données simulées)

Période : du lundi 15/11/2021 au samedi 14/11/2026, soit 261 semaines et 1 566 jours d'ouverture (du lundi au samedi).
Format : CSV, séparateur `;`, décimale `,`, UTF-8. Les fichiers sont générés par `simulation/generer_3PH_historique5ans.py` (graine fixe, donc résultat identique à chaque génération).

| Code | Pharmacie | Type | Assortiment | Têtes de gondole |
|---|---|---|---|---|
| PH01 | Pharmacie du Centre (Lyon 2e, 3 caisses) | standard | 150 produits sur 200 | 10 |
| PH02 | Pharmacie des Tilleuls (Bron, 2 caisses) | standard | 150 produits sur 200, mix différent | 10 (Orthopédie à la place de Minceur) |
| PH03 | Pharmacie Test (1 caisse) | **contrôle** | PARA0001 à PARA0150 | 10 (comme PH01) |

## Les 15 fichiers
| Domaine | Fichier | Grain (1 ligne =) | Lignes |
|---|---|---|---|
| Référentiel | `pharmacies` | 1 pharmacie | 3 |
| | `fournisseurs` | 1 fournisseur | 8 |
| | `produits` | 1 produit (catalogue v2, EAN-13 fictifs, TVA) | 200 |
| | `tarifs` | 1 prix d'une pharmacie pour une période | 2 100 |
| | `assortiment` | 1 produit référencé dans 1 pharmacie | 450 |
| | `tetes_de_gondole` | 1 TG d'une pharmacie (catégorie) | 30 |
| Marketing | `diffusions_tg` | 1 produit exposé sur 1 TG, pendant 1 ou 2 semaines | 3 723 |
| Ventes | `ventes` | 1 ticket de caisse | 462 882 |
| | `lignes_vente` | 1 produit d'un ticket | 845 354 |
| | `manquants` | 1 demande non servie (rupture), par jour et par produit | 3 508 |
| Stock | `stock_initial` | inventaire au 14/11/2021, par produit | 450 |
| | `commandes` / `lignes_commande` | 1 commande fournisseur (le samedi) / 1 produit commandé | 6 193 / 58 046 |
| | `receptions` / `lignes_reception` | 1 bon de livraison (le lundi) / 1 ligne reçue (lot, péremption) | 6 172 / 57 617 |

Il n'y a **pas de table de stock** : le stock se reconstruit avec `stock_initial + reçu − vendu`.
Il n'y a **pas de colonne « demande »** non plus : on la reconstitue avec `vendu + manquants`.
Les **ventes faites en tête de gondole ne sont pas marquées** : elles sont incluses dans les ventes. Seul `diffusions_tg` indique quel produit était exposé, et l'effet de l'exposition doit être retrouvé par l'analyse (environ +45 % de demande pendant une diffusion).

## Pharmacies standard (PH01, PH02) : chiffres clés
| | PH01 | PH02 |
|---|---|---|
| CA TTC 2022 → 2025 | 1,15 M€ → 1,43 M€ | 0,67 M€ → 0,79 M€ |
| Tickets par jour / panier moyen | 91 / 46 € | 54 / 44 € |
| Semaines produit en rupture | 1,8 % | 2,0 % |
| Réceptions en retard (1 à 3 semaines) | 4,8 % | 6,8 % |
| Diffusions TG sur 5 ans | 1 545 | 1 578 |

La demande suit une saisonnalité par catégorie (apprise sur le v2 : solaire en été, rhume en hiver…) et une croissance de +4,5 %/an pour PH01 et +2,5 %/an pour PH02. Les prix sont révisés chaque premier lundi de janvier (+1,5 à +4 %). Les commandes se déclenchent au point de commande (stock + en-cours < prévision × (délai + 1,5)), arrondies au colis.

## PH03 – Pharmacie Test : des chiffres ronds à tous les niveaux
| Niveau | Règle | Valeur nominale |
|---|---|---|
| Ventes | chaque produit vend **4 unités par jour** (24 par semaine) | 600 articles par jour |
| Tickets | **150 tickets par jour**, un toutes les 4 min de 9h00 à 18h56 ; ticket = 2 produits × 2 unités | panier de 40 € |
| Prix | **10,00 € TTC** pour tous les produits (achat 5,00 € HT), puis **11,00 €** (achat 5,50 €) à partir du **01/01/2025** | **6 000 € par jour** (6 600 € à partir de 2025) |
| Commandes | chaque samedi, **commande = quantité vendue de la semaine**, soit 1 commande par fournisseur (8) | 24 unités par produit |
| Réceptions | le lundi, exactement au délai standard | numéro de lot `LOTaaaammjj` |
| Stock | stock de fin de semaine de **24 unités par produit** | valeur 18 000 € HT |
| TG | chaque TG expose **1 produit la 1re semaine de chaque mois** (lundi entre le 1er et le 7), en suivant l'ordre des codes de sa catégorie ; ce produit vend **8 unités par jour** cette semaine-là | +24 unités par diffusion, 120 diffusions par an |

Effets volontaires à retrouver :
- **Après une diffusion TG**, le stock du produit tombe à 0 sans rupture, pendant `délai` semaines (le temps que la commande plus grosse arrive).
- **Rupture contrôlée** : les livraisons de **PARA0092** prévues les 17/03 et 24/03/2025 arrivent ensemble le 31/03/2025. Résultat : **1 seule semaine de rupture dans tout PH03** (celle du 24/03/2025), **24 unités non servies** (4 par jour), 2 lignes de réception en retard.
- **Démarrage** : le stock initial vaut 24 × (délai + 1). Le stock n'atteint donc 24 qu'au bout de `délai` semaines.

Valeurs attendues par année civile, calculées par formule (`simulation/attendus_ph03.py` → `resultats_attendus_PH03.csv`) :

| Année | Jours | Diffusions | Tickets | Lignes | Articles | CA TTC |
|---|---|---|---|---|---|---|
| 2021 | 41 | 10 | 6 150 | 12 300 | 24 840 | 248 400 |
| 2022 | 313 | 120 | 46 950 | 93 900 | 190 680 | 1 906 800 |
| 2023 | 312 | 120 | 46 800 | 93 600 | 190 080 | 1 900 800 |
| 2024 | 314 | 120 | 47 100 | 94 200 | 191 280 | 1 912 800 |
| 2025 | 313 | 120 | 46 950 | 93 888 | 190 656 | 2 097 216 |
| 2026 | 273 | 110 | 40 950 | 81 900 | 166 440 | 1 830 840 |

**PH03 est une pharmacie de contrôle :** il faut l'exclure des indicateurs présentés aux sponsors, avec le filtre `pharmacies.type = 'standard'`.
