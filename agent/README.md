# agent/ — agent IA (à construire)

Les « outils » de l'agent seront les fonctions du moteur : l'agent choisit l'outil et rédige la réponse,
mais les chiffres viennent des mêmes calculs que les pages.

| Question | Fonction |
|---|---|
| « Quel effet ont eu les diffusions du produit X ? » | `produit.fiche_produit` |
| « Quelle TG est la moins occupée ? » | `emplacement.fiche_emplacement` |
| « Quels écrans rapportent le plus ? » | `parc.performance_parc` |
| « Quels produits risquent la rupture ce mois-ci ? » | `rupture.calculer_risques` |
| Toute autre question chiffrée sur les données | `chargement.requete` (SQL sur la base) |
