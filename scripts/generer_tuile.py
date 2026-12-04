"""
generer_tuile.py
================
Génère une tuile HTML « Couverture des produits à risque » à partir du
fichier produit par risque_rupture.py.

Usage :
  python generer_tuile.py data/processed/risques_rupture.csv
  python generer_tuile.py data/processed/risques_rupture.csv --top 8 --horizon 30
"""

import argparse
import html
import os

import pandas as pd

# Couleurs selon le niveau de risque (mêmes seuils que risque_rupture.py)
COULEURS = {"probable": "#d9534f", "à surveiller": "#f0a33a", "faible": "#3fb6a8"}


def lire_resultats(chemin):
    return pd.read_csv(chemin, sep=";", decimal=",", encoding="utf-8-sig")


def selectionner(df, horizon, top):
    """Les `top` produits ayant la plus forte probabilité de rupture à `horizon` jours."""
    col = f"proba_rupture_{horizon}j"
    return df.sort_values([col, "couverture_jours"], ascending=[False, True]).head(top)


def ligne_html(p, horizon):
    """Une ligne de la tuile : libellé + code à gauche, couverture en jours à droite."""
    risque = p[f"risque_{horizon}j"]
    couleur = COULEURS[risque]
    proba = p[f"proba_rupture_{horizon}j"]
    jours = p["couverture_jours"]
    jours_txt = "0" if jours < 1 else f"{jours:.0f}"
    info = (f"Stock {p['stock_actuel']} · en-cours {p['en_cours_fournisseur']} · "
            f"risque {int(proba * 100)} % à {horizon} j")
    return f"""
      <li class="ligne" title="{html.escape(info)}">
        <span class="pastille" style="background:{couleur}"></span>
        <span class="libelle">{html.escape(p['libelle'])}
          <small>{html.escape(p['code_produit'])} · {int(proba * 100)} %</small></span>
        <span class="valeur" style="color:{couleur}">{jours_txt}<small> j</small></span>
      </li>"""


def page_html(lignes, horizon, date_calcul):
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Couverture produits à risque</title>
<style>
  body {{ background:#f4f6f8; font-family:"Segoe UI", "Open Sans", Arial, sans-serif; padding:24px; }}
  .tuile {{ width:300px; background:#fff; border:1px solid #dfe3e8; border-radius:6px;
           box-shadow:0 1px 3px rgba(0,0,0,.06); padding:14px 18px 8px; }}
  .tuile h2 {{ margin:0; font-size:20px; font-weight:600; color:#2f3e4e; }}
  .sous-titre {{ font-size:12px; color:#8a96a3; margin:2px 0 8px; }}
  .tuile ul {{ list-style:none; margin:0; padding:0; }}
  .ligne {{ display:flex; align-items:center; gap:10px; padding:9px 0;
           border-bottom:1px solid #eef1f4; cursor:default; }}
  .ligne:last-child {{ border-bottom:none; }}
  .pastille {{ width:8px; height:8px; border-radius:50%; flex:none; }}
  .libelle {{ flex:1; font-size:14px; color:#2f3e4e; line-height:1.2; }}
  .libelle small {{ display:block; font-size:11px; color:#8a96a3; }}
  .valeur {{ font-size:15px; font-weight:600; }}
  .valeur small {{ font-size:11px; font-weight:400; }}
  .legende {{ display:flex; gap:12px; font-size:11px; color:#8a96a3; padding:8px 0 4px;
             border-top:1px solid #eef1f4; }}
  .legende i {{ display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:4px; }}
</style>
</head>
<body>
  <div class="tuile">
    <h2>Couverture produits à risque</h2>
    <div class="sous-titre">Jours de stock restants · risque à {horizon} j · calcul du {date_calcul}</div>
    <ul>{''.join(lignes)}
    </ul>
    <div class="legende">
      <span><i style="background:{COULEURS['probable']}"></i>probable</span>
      <span><i style="background:{COULEURS['à surveiller']}"></i>à surveiller</span>
      <span><i style="background:{COULEURS['faible']}"></i>faible</span>
    </div>
  </div>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("resultats", help="fichier risques_rupture.csv")
    ap.add_argument("--top", type=int, default=5, help="nombre de produits affichés")
    ap.add_argument("--horizon", type=int, choices=[15, 30, 60], default=15)
    ap.add_argument("--date-calcul", default="", help="date affichée dans la tuile")
    ap.add_argument("--sortie", default="tuile_couverture.html")
    args = ap.parse_args()

    df = lire_resultats(args.resultats)
    top = selectionner(df, args.horizon, args.top)
    lignes = [ligne_html(p, args.horizon) for _, p in top.iterrows()]

    date_calcul = args.date_calcul or pd.Timestamp.today().strftime("%d/%m/%Y")
    # crée le dossier de sortie s'il manque ; ne fait rien s'il existe déjà
    os.makedirs(os.path.dirname(args.sortie) or ".", exist_ok=True)
    with open(args.sortie, "w", encoding="utf-8") as f:
        f.write(page_html(lignes, args.horizon, date_calcul))
    print(f"Tuile écrite : {args.sortie} ({len(lignes)} produits)")


if __name__ == "__main__":
    main()
