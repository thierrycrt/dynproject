"""Dynamics : analyse des ventes de parapharmacie et des diffusions en magasin.

Modules :
  config           chemins et règles métier
  etl              construction du schéma en étoile à partir des données brutes
  chargement       lecture des tables du schéma en étoile
  transformations  préparation des données (diffusions par semaine, périodes...)
  indicateurs      calculs métier (ventes avec / sans diffusion, référence sans écran)
  graphiques       restitution (graphiques matplotlib, page HTML interactive)
"""
__version__ = "0.1.0"
