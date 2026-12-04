"""
generer_tuile.py
================
Génère la tuile HTML « Couverture produits à risque » à partir du fichier
produit par risque_rupture.py, en remplissant le template templates/tuile.html.j2.

Le script ne contient plus de HTML : il prépare les DONNÉES de la tuile,
le template s'occupe de la PRÉSENTATION.

Usage :
  python generer_tuile.py data/processed/risques_rupture.csv --sortie out/tuile_couverture.html
  python generer_tuile.py data/processed/risques_rupture.csv --top 8 --horizon 30
"""

import argparse
import os
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

# Dossier des templates : <projet>/src/dynproject/templates,
# le script étant dans <projet>/scripts
RACINE_PROJET = Path(__file__).resolve().parent.parent
DOSSIER_TEMPLATES = RACINE_PROJET / "src" / "dynproject" / "templates"

# Couleurs selon le niveau de risque (mêmes seuils que risque_rupture.py)
COULEURS = {"probable": "#d9534f", "à surveiller": "#f0a33a", "faible": "#3fb6a8"}


def lire_resultats(chemin):
    return pd.read_csv(chemin, sep=";", decimal=",", encoding="utf-8-sig")


def selectionner(df, horizon, top):
    """Les `top` produits ayant la plus forte probabilité de rupture à `horizon` jours."""
    col = f"proba_rupture_{horizon}j"
    return df.sort_values([col, "couverture_jours"], ascending=[False, True]).head(top)


def preparer_ligne(p, horizon):
    """Transforme une ligne du CSV en dictionnaire attendu par le template."""
    proba = int(p[f"proba_rupture_{horizon}j"] * 100)   # tronqué : 99,5 % -> 99 %
    jours = p["couverture_jours"]
    return {
        "libelle": p["libelle"],
        "detail": f"{p['code_produit']} · {proba} %",
        "valeur": "0" if jours < 1 else f"{jours:.0f}",
        "unite": "j",
        "couleur": COULEURS[p[f"risque_{horizon}j"]],
        "infobulle": (f"Stock {p['stock_actuel']} · en-cours {p['en_cours_fournisseur']} · "
                      f"risque {proba} % à {horizon} j"),
    }


def preparer_tuile(df, horizon, top, date_calcul):
    """Construit toutes les données de la tuile (aucun HTML ici)."""
    return {
        "titre": "Couverture produits à risque",
        "sous_titre": f"Jours de stock restants · risque à {horizon} j · calcul du {date_calcul}",
        "lignes": [preparer_ligne(p, horizon) for _, p in selectionner(df, horizon, top).iterrows()],
        "legende": [{"libelle": niveau, "couleur": c} for niveau, c in COULEURS.items()],
    }


def rendre(tuile, nom_template, dossier_templates):
    """Remplit le template Jinja2 avec les données de la tuile."""
    env = Environment(
        loader=FileSystemLoader(dossier_templates),
        autoescape=select_autoescape(["html", "j2"]),   # protège contre < > & dans les données
        trim_blocks=True, lstrip_blocks=True,          # HTML de sortie plus propre
    )
    return env.get_template(nom_template).render(tuile=tuile)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("resultats", help="fichier risques_rupture.csv")
    ap.add_argument("--top", type=int, default=5, help="nombre de produits affichés")
    ap.add_argument("--horizon", type=int, choices=[15, 30, 60], default=15)
    ap.add_argument("--date-calcul", default="", help="date affichée dans la tuile")
    ap.add_argument("--template", default="tuile.html.j2")
    ap.add_argument("--dossier-templates", default=str(DOSSIER_TEMPLATES))
    ap.add_argument("--sortie", default="tuile_couverture.html")
    args = ap.parse_args()

    df = lire_resultats(args.resultats)
    date_calcul = args.date_calcul or pd.Timestamp.today().strftime("%d/%m/%Y")
    tuile = preparer_tuile(df, args.horizon, args.top, date_calcul)
    page = rendre(tuile, args.template, args.dossier_templates)

    # crée le dossier de sortie s'il manque ; ne fait rien s'il existe déjà
    os.makedirs(os.path.dirname(args.sortie) or ".", exist_ok=True)
    with open(args.sortie, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Tuile écrite : {args.sortie} ({len(tuile['lignes'])} produits)")


if __name__ == "__main__":
    main()
