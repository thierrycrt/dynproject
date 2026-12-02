"""Préparation des données : mise au même grain, marquage, périodes.

Aucune fonction ici n'affiche ni n'écrit de fichier : elles prennent des DataFrames
et rendent des DataFrames. C'est ce qui les rend testables et réutilisables
(scripts, interface Streamlit, agent IA).
"""
import pandas as pd

SEMAINE = pd.Timedelta(weeks=1)


def semaines_en_diffusion(diffusions: pd.DataFrame) -> pd.DataFrame:
    """Passe du grain « 1 ligne = 1 diffusion » au grain « 1 ligne = 1 semaine diffusée ».

    Une diffusion de 2 semaines qui commence le 2026-08-10 donne 2 lignes :
    2026-08-10 et 2026-08-17. Deux diffusions la même semaine comptent une seule fois.
    Colonnes rendues : semaine, code_produit.
    """
    d = diffusions.loc[diffusions.index.repeat(diffusions["nb_semaines"])].copy()
    rang = d.groupby(level=0).cumcount()  # 0, 1, ... pour chaque semaine d'une diffusion
    d["semaine"] = d["date_debut"] + pd.to_timedelta(rang * 7, unit="D")
    return d[["semaine", "code_produit"]].drop_duplicates().reset_index(drop=True)


def marquer_diffusion(ventes: pd.DataFrame, diffusions: pd.DataFrame) -> pd.DataFrame:
    """Ajoute à chaque ligne de vente la colonne booléenne `diffuse`.

    Jointure à gauche sur (semaine, code_produit) : toutes les semaines de vente sont gardées.
    """
    sem = semaines_en_diffusion(diffusions).assign(diffuse=True)
    v = ventes.merge(sem, on=["semaine", "code_produit"], how="left")
    v["diffuse"] = v["diffuse"].notna()
    return v


def dernier_mois_complet(derniere_semaine: pd.Timestamp) -> pd.Period:
    """Si la semaine suivante tombe encore dans le même mois, ce mois n'est pas terminé."""
    mois = derniere_semaine.to_period("M")
    return mois - 1 if (derniere_semaine + SEMAINE).to_period("M") == mois else mois


def filtrer_periode(ventes: pd.DataFrame, granularite: str = "semaine", nb: int = 52):
    """Garde les nb dernières périodes et ajoute la colonne `periode`.

    granularite = "semaine" : periode = lundi de la semaine, nb dernières semaines.
    granularite = "mois"    : periode = 1er jour du mois, nb derniers mois COMPLETS
                              (une semaine est rattachée au mois de son lundi).
    Retourne (ventes filtrées, texte décrivant la période).
    """
    if granularite == "mois":
        fin = dernier_mois_complet(ventes["semaine"].max())
        debut = fin - (nb - 1)
        mois = ventes["semaine"].dt.to_period("M")
        v = ventes[mois.between(debut, fin)].copy()
        v["periode"] = v["semaine"].dt.to_period("M").dt.to_timestamp()
        return v, f"{debut} à {fin}"
    if granularite == "semaine":
        fin = ventes["semaine"].max()
        debut = fin - (nb - 1) * SEMAINE
        v = ventes[ventes["semaine"].between(debut, fin)].copy()
        v["periode"] = v["semaine"]
        return v, f"semaines du {debut.date()} au {fin.date()}"
    raise ValueError(f"granularite doit valoir 'mois' ou 'semaine', pas {granularite!r}")


def blocs_consecutifs(semaines) -> list:
    """Regroupe des semaines en blocs de semaines qui se suivent : [[s1, s2], [s7], ...]."""
    blocs = []
    for s in sorted(semaines):
        if blocs and s - blocs[-1][-1] == SEMAINE:
            blocs[-1].append(s)
        else:
            blocs.append([s])
    return blocs


def statut_semaines(semaines: pd.Index, diffusees: set, nb_apres: int) -> list:
    """Statut de chaque semaine : 'diffusee', 'apres' (les nb_apres suivant une diffusion) ou 'hors'."""
    apres = {b[-1] + k * SEMAINE for b in blocs_consecutifs(diffusees)
             for k in range(1, nb_apres + 1)} - set(diffusees)
    return ["diffusee" if s in diffusees else "apres" if s in apres else "hors" for s in semaines]
