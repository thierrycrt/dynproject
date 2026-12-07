"""Dynamics : ventes de parapharmacie, stocks et effet des diffusions sur écrans en magasin,
pour 3 pharmacies (PH01, PH02 standard ; PH03 pharmacie test). Chaque analyse porte sur une pharmacie.

Les modules, du plus bas niveau au plus haut (chacun n'utilise que ceux du dessus) :

  config       chemins, format des fichiers, règles métier
  chargement   lecture / écriture des tables, objet Etoile (la vue d'une pharmacie en mémoire)
  etl          sources des 3 pharmacies (data/raw) -> schéma en étoile (data/processed) + contrôles
  diffusions   mise au grain « 1 ligne = 1 semaine diffusée », blocs, statut des semaines
  reference    le contrefactuel : ventes estimées sans écran
  produit      indicateurs d'un produit          -> page fiche produit
  emplacement  indicateurs d'une tête de gondole  -> page fiche emplacement
  parc         indicateurs de tout le parc       -> page ventes_TGs
  pages        transforme les résultats en pages HTML (aucun calcul)
  prevision    prévision de la demande des 4 prochaines semaines (scikit-learn)
  rupture      risque de rupture à 15 / 30 / 60 jours des produits en stock (Monte-Carlo)
"""
__version__ = "3.0.0"
