"""Préparer les diffusions pour les comparer aux ventes.

Problème de grain : fait_ventes_stock a 1 ligne par semaine, fait_diffusions 1 ligne par diffusion
(avec une durée). Pour les relier, on ramène les diffusions au grain « 1 ligne = 1 semaine diffusée ».
"""
import pandas as pd

SEMAINE = pd.Timedelta(weeks=1)


def semaines_en_diffusion(diffusions: pd.DataFrame, avec_id: bool = False) -> pd.DataFrame:
    """Une ligne par (semaine, produit) diffusé. avec_id=True garde aussi la colonne id_diffusion.

    Une diffusion de 2 semaines qui commence le 2026-08-10 donne 2 lignes : 2026-08-10 et 2026-08-17.
    index.repeat(nb_semaines) duplique chaque diffusion autant de fois qu'elle dure ;
    cumcount() numérote les copies 0, 1, ... pour décaler la date de 0, 7, ... jours.
    Un produit diffusé à deux endroits la même semaine ne compte qu'une fois (drop_duplicates).
    """
    d = diffusions.loc[diffusions.index.repeat(diffusions["nb_semaines"])].copy()
    rang = d.groupby(level=0).cumcount()
    d["semaine"] = d["date_debut"] + pd.to_timedelta(rang * 7, unit="D")
    colonnes = ["semaine", "code_produit"] + (["id_diffusion"] if avec_id else [])
    return d[colonnes].drop_duplicates(["semaine", "code_produit"]).reset_index(drop=True)


def blocs_consecutifs(semaines) -> list:
    """Regroupe des semaines en blocs de semaines qui se suivent : [[s1, s2], [s7], ...]."""
    blocs = []
    for s in sorted(semaines):
        if blocs and s - blocs[-1][-1] == SEMAINE:
            blocs[-1].append(s)
        else:
            blocs.append([s])
    return blocs


def statut_semaines(semaines, diffusees: set, nb_apres: int) -> list:
    """Statut de chaque semaine : 'diffusee', 'apres' (les nb_apres qui suivent une diffusion) ou 'hors'."""
    apres = {b[-1] + k * SEMAINE for b in blocs_consecutifs(diffusees)
             for k in range(1, nb_apres + 1)} - set(diffusees)
    return ["diffusee" if s in diffusees else "apres" if s in apres else "hors" for s in semaines]
