"""Le contrefactuel : combien le produit aurait-il vendu sans écran ?

Méthode « naïf saisonnier recalé » (pas de modèle d'apprentissage) :

    référence(s) = demande de l'an dernier autour de s (moyenne de s-53, s-52, s-51)
                   x facteur de niveau

    facteur de niveau = demande des 4 semaines avant la diffusion, cette année
                        / demande des 4 mêmes semaines, l'an dernier

- l'an dernier, même période  -> reprend la saisonnalité ;
- la moyenne sur 3 semaines   -> évite qu'une semaine à 0 par hasard fausse tout ;
- le facteur de niveau        -> tient compte de la tendance (le produit vend plus ou moins qu'il y a un an) ;
- `demande` et non `qte_vendue` -> une rupture l'an dernier ne fait pas baisser la référence.
Si l'historique manque : moyenne des 4 semaines précédentes.
"""
import pandas as pd

from . import config
from .diffusions import SEMAINE

AN = config.SEMAINES_PAR_AN * SEMAINE


def reference_sans_ecran(historique: pd.DataFrame, bloc: list) -> list:
    """Référence (en unités) pour chaque semaine d'un bloc de semaines diffusées consécutives.

    historique : toutes les semaines du produit, indexées par semaine (Etoile.historique).
    """
    demande = historique["demande"]
    n = config.SEMAINES_AVANT_REFERENCE
    avant = [bloc[0] - k * SEMAINE for k in range(1, n + 1)]
    somme_avant = demande.reindex(avant).sum()
    somme_avant_n1 = demande.reindex([s - AN for s in avant]).sum()
    facteur = somme_avant / somme_avant_n1 if somme_avant_n1 > 0 else None

    refs = []
    for s in bloc:
        n1 = demande.reindex([s - AN - SEMAINE, s - AN, s - AN + SEMAINE]).mean()
        if facteur is not None and pd.notna(n1) and n1 > 0:
            refs.append(float(n1 * facteur))
        else:
            refs.append(float(somme_avant / n))
    return refs
