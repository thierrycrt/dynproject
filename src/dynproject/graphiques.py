"""Restitution : graphiques matplotlib (PNG) et page HTML interactive.

Ces fonctions ne calculent rien : elles reçoivent les tableaux produits par `indicateurs`.
"""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # pas de fenêtre : on enregistre directement les images
import matplotlib.pyplot as plt
import pandas as pd

COULEUR_SANS = "#9fb7d4"
COULEUR_AVEC = "#d9480f"
DOSSIER_TEMPLATES = Path(__file__).parent / "templates"

UNITES = {"qte_vendue": "unités vendues", "ca_ttc": "CA TTC (€)"}


def _enregistrer(fig, chemin: Path) -> Path:
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(chemin, dpi=130)
    plt.close(fig)
    return chemin


def etiquette_periode(periode: pd.Timestamp, granularite: str) -> str:
    """03/26 pour un mois, S12/26 (semaine ISO) pour une semaine."""
    if granularite == "mois":
        return periode.strftime("%m/%y")
    annee, num, _ = periode.isocalendar()
    return f"S{num:02d}/{annee % 100:02d}"


# ---------- Comparaison avec / sans diffusion (top produits) ----------
def barres_top_diffusion(tableau: pd.DataFrame, titre: str, chemin: Path, top: int = 10) -> Path:
    """Barres côte à côte : ventes hebdo moyennes en diffusion / hors diffusion."""
    t = tableau.head(top)
    x = range(len(t))
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar([i - 0.2 for i in x], t["qte_moy_sem_diffusion"], width=0.4, label="Semaines en diffusion")
    ax.bar([i + 0.2 for i in x], t["qte_moy_sem_hors_diffusion"], width=0.4, label="Semaines hors diffusion")
    ax.set_xticks(list(x), t["libelle"], rotation=35, ha="right")
    ax.set_ylabel("Unités vendues / semaine")
    ax.set_title(titre)
    ax.legend()
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _enregistrer(fig, chemin)


# ---------- Barres empilées par période ----------
def barres_empilees(ax, donnees: pd.DataFrame, mesure: str, titre: str,
                    granularite: str, max_etiquettes: int = 13) -> None:
    """Sans diffusion en bas, avec diffusion au-dessus, une barre par période."""
    x = list(range(len(donnees)))
    sans = donnees[f"{mesure}_sans_diffusion"]
    avec = donnees[f"{mesure}_avec_diffusion"]
    largeur = 0.8 if granularite == "mois" else 1.0
    ax.bar(x, sans, width=largeur, color=COULEUR_SANS, label="Sans diffusion")
    ax.bar(x, avec, width=largeur, bottom=sans, color=COULEUR_AVEC, label="Avec diffusion")
    pas = max(1, math.ceil(len(x) / max_etiquettes))  # trop de barres en hebdo : 1 étiquette sur `pas`
    ax.set_xticks(x[::pas], [etiquette_periode(p, granularite) for p in donnees["periode"]][::pas],
                  rotation=90, fontsize=7)
    ax.set_title(titre, fontsize=9)
    ax.tick_params(axis="y", labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)


def graphique_global(cumul: pd.DataFrame, mesure: str, granularite: str, titre: str, chemin: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11 if granularite == "mois" else 14, 5))
    barres_empilees(ax, cumul, mesure, titre, granularite, max_etiquettes=26)
    ax.title.set_fontsize(12)
    ax.tick_params(axis="x", labelsize=9)
    ax.set_ylabel(UNITES[mesure])
    ax.legend()
    fig.tight_layout()
    return _enregistrer(fig, chemin)


def grille_produits(detail: pd.DataFrame, codes: list, mesure: str, granularite: str,
                    titre: str, chemin: Path) -> Path:
    """Un petit graphique par produit, 4 par ligne."""
    ncols = min(4, len(codes))
    nrows = math.ceil(len(codes) / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4 * ncols, 3 * nrows), squeeze=False)
    for ax, code in zip(axes.flat, codes):
        d = detail[detail["code_produit"] == code]
        barres_empilees(ax, d, mesure, f"{code} {d['libelle'].iat[0][:28]}", granularite)
    for ax in list(axes.flat)[len(codes):]:
        ax.set_visible(False)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncols=2)
    fig.suptitle(titre, x=0.01, ha="left", fontsize=11)
    fig.tight_layout(rect=(0, 0.4 / (3 * nrows), 1, 1 - 0.55 / (3 * nrows)))
    return _enregistrer(fig, chemin)


# ---------- Page HTML interactive d'un produit ----------
def _num(x, dec=None):
    """Nombre Python « propre » pour le JSON (None à la place de NaN)."""
    if x is None or pd.isna(x):
        return None
    return round(float(x), dec) if dec is not None else float(x)


def page_html_produit(fiche: dict, chemin: Path) -> Path:
    """Fiche produit autonome (indicateurs.fiche_produit) : indicateurs clés, ventes hebdo avec
    bandes de diffusion et référence, ventes mensuelles, tableau des diffusions, points d'attention.
    Le détail s'affiche au survol de la souris."""
    serie, mois, diff = fiche["serie"], fiche["mois"], fiche["diffusions"]
    donnees = {
        "code": fiche["code"],
        "produit": fiche["produit"],
        "kpi": fiche["kpi"],
        "nb_apres": fiche["nb_apres"],
        "semaines": [{"d": s.strftime("%Y-%m-%d"), "q": int(r["qte_vendue"]), "ca": _num(r["ca_ttc"], 2),
                      "statut": r["statut"], "ref": _num(r["reference"]), "rupture": int(r["rupture"]),
                      "perdues": int(r["ventes_perdues"]), "promo": int(r["promo"])}
                     for s, r in serie.iterrows()],
        "bandes": [{"debut": b["debut"].strftime("%Y-%m-%d"), "fin": b["fin"].strftime("%Y-%m-%d"),
                    "pct": b["pct"]} for b in fiche["bandes"]],
        "mois": [{"mois": str(r["mois"]), "total": int(r["qte_vendue_total"]),
                  "avec": int(r["qte_vendue_avec_diffusion"]), "sans": int(r["qte_vendue_sans_diffusion"]),
                  "ca": _num(r["ca_ttc_total"], 2), "nb_sem": int(r["nb_semaines"]),
                  "nb_sem_diff": int(r["nb_semaines_diffusion"]), "partiel": bool(r["partiel"])}
                 for _, r in mois.iterrows()],
        "diffusions": [{"debut": r["date_debut"].strftime("%Y-%m-%d"), "fin": r["date_fin"].strftime("%Y-%m-%d"),
                        "nb_sem": int(r["nb_semaines"]), "emplacement": r["emplacement"],
                        "campagne": r["campagne"], "vendu": int(r["qte_vendue"]), "ref": _num(r["reference"]),
                        "ecart": None if pd.isna(r["ecart_%"]) else int(r["ecart_%"]),
                        "promo": bool(r["promo"]), "rupture": bool(r["rupture"]),
                        "vitrine": r["type_emplacement"] == "Vitrine"}
                       for _, r in diff.iterrows()],
    }
    modele = (DOSSIER_TEMPLATES / "ventes_hebdo_produit.html").read_text(encoding="utf-8")
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(modele.replace("__DONNEES__", json.dumps(donnees, ensure_ascii=False)), encoding="utf-8")
    return chemin
