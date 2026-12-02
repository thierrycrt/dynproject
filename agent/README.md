# agent/ — agent IA (à construire)

Emplacement prévu pour l'agent IA générative du projet.

Principe : les **outils** de l'agent sont les fonctions du moteur `src/dynproject`.
L'agent choisit quel outil appeler et formule la réponse, mais les chiffres viennent
toujours des mêmes calculs que les graphiques et l'interface. Exemples d'outils :

| Outil de l'agent | Fonction appelée |
|---|---|
| « Quel effet ont eu les diffusions sur le produit X ? » | `indicateurs.serie_hebdo_produit` |
| « Quels produits diffusés vendent le plus ? » | `indicateurs.synthese_diffusion_par_produit` |
| « Ventes mensuelles avec / sans diffusion » | `indicateurs.ventes_par_periode` |

Le choix de la bibliothèque (SDK d'un fournisseur de LLM, framework d'agents...) se fera à cette étape.
