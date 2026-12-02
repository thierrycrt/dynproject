"""Ventes et CA des produits en diffusion sur la dernière année.

Lit les tables du schéma en étoile produites par build_star.py et calcule, pour
chaque produit diffusé sur les 52 dernières semaines :
  - la quantité vendue et le CA TTC sur l'année ;
  - la quantité et le CA pendant les semaines de diffusion ;
  - les ventes hebdomadaires moyennes en diffusion / hors diffusion, et l'écart en %.

Sorties : un CSV au format français (; et ,) et un graphique PNG du top 10.

Usage :
  py analyse_diffusion.py                      (valeurs par défaut : data/ -> out/)
  py analyse_diffusion.py --data data --out out --semaines 52 --top 10
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # pas de fenêtre : on enregistre directement le PNG
import matplotlib.pyplot as plt
import pandas as pd


def lire_table(dossier: Path, nom: str) -> pd.DataFrame:
    """Lit un CSV du schéma en étoile (séparateur ; et décimale ,)."""
    return pd.read_csv(dossier / f"{nom}.csv", sep=";", decimal=",")


def semaines_en_diffusion(diffusions: pd.DataFrame) -> pd.DataFrame:
    """Transforme chaque diffusion (date_debut + nb_semaines) en une ligne par semaine.

    Une diffusion de 2 semaines qui commence le 2026-06-15 donne 2 lignes :
    2026-06-15 et 2026-06-22. On peut ensuite faire une jointure avec
    fait_ventes_stock sur (semaine, code_produit).
    """
    d = diffusions.loc[diffusions.index.repeat(diffusions["nb_semaines"])].copy()
    rang = d.groupby(level=0).cumcount()  # 0, 1, ... pour chaque semaine de la diffusion
    d["semaine"] = d["date_debut"] + pd.to_timedelta(rang * 7, unit="D")
    return (d[["semaine", "code_produit"]]
            .drop_duplicates()                # deux diffusions la même semaine = 1 semaine diffusée
            .assign(en_diffusion=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=Path("data"),
                        help="dossier contenant les tables du schéma en étoile (défaut : data)")
    parser.add_argument("--out", type=Path, default=Path("out"),
                        help="dossier de sortie (défaut : out)")
    parser.add_argument("--semaines", type=int, default=52,
                        help="nombre de semaines analysées, en partant de la dernière (défaut : 52)")
    parser.add_argument("--top", type=int, default=10,
                        help="nombre de produits dans le graphique (défaut : 10)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    # ---------- 1. Chargement ----------
    ventes = lire_table(args.data, "fait_ventes_stock")
    diffusions = lire_table(args.data, "fait_diffusions")
    produits = lire_table(args.data, "dim_produit")
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])

    # ---------- 2. Période : les N dernières semaines des données ----------
    fin = ventes["semaine"].max()
    debut = fin - pd.Timedelta(weeks=args.semaines - 1)
    print(f"Période analysée : semaines du {debut.date()} au {fin.date()}")

    diff_periode = diffusions[diffusions["date_debut"].between(debut, fin)]
    print(f"Diffusions : {len(diff_periode)} "
          f"({diff_periode['id_emplacement'].str[:2].value_counts().to_dict()}), "
          f"produits concernés : {diff_periode['code_produit'].nunique()}")

    # ---------- 3. Repérer les semaines diffusées dans les ventes ----------
    v = ventes[ventes["semaine"].between(debut, fin)]
    v = v[v["code_produit"].isin(diff_periode["code_produit"])]  # seulement les produits diffusés
    v = v.merge(semaines_en_diffusion(diff_periode), on=["semaine", "code_produit"], how="left")
    v["en_diffusion"] = v["en_diffusion"].fillna(False).astype(bool)

    # ---------- 4. Indicateurs par produit ----------
    annee = v.groupby("code_produit").agg(
        nb_semaines_diffusion=("en_diffusion", "sum"),
        qte_vendue_annee=("qte_vendue", "sum"),
        ca_ttc_annee=("ca_ttc", "sum"),
    )
    pendant = (v[v["en_diffusion"]].groupby("code_produit")
               .agg(qte_vendue_pendant_diffusion=("qte_vendue", "sum"),
                    ca_ttc_pendant_diffusion=("ca_ttc", "sum"),
                    qte_moy_sem_diffusion=("qte_vendue", "mean")))
    hors = (v[~v["en_diffusion"]].groupby("code_produit")
            .agg(qte_moy_sem_hors_diffusion=("qte_vendue", "mean")))

    resultat = (annee.join(pendant).join(hors).reset_index()
                .merge(produits[["code_produit", "libelle", "categorie", "marque"]], on="code_produit"))
    resultat["ecart_%"] = (resultat["qte_moy_sem_diffusion"]
                           / resultat["qte_moy_sem_hors_diffusion"] - 1) * 100
    resultat = resultat[[
        "code_produit", "libelle", "categorie", "marque", "nb_semaines_diffusion",
        "qte_vendue_annee", "ca_ttc_annee", "qte_vendue_pendant_diffusion",
        "ca_ttc_pendant_diffusion", "qte_moy_sem_diffusion", "qte_moy_sem_hors_diffusion", "ecart_%",
    ]].sort_values("ca_ttc_annee", ascending=False).round(1)

    # ---------- 5. Synthèse ----------
    ca_magasin = ventes.loc[ventes["semaine"].between(debut, fin), "ca_ttc"].sum()
    print(f"CA TTC annuel des produits diffusés : {resultat['ca_ttc_annee'].sum():,.0f} € "
          f"({resultat['ca_ttc_annee'].sum() / ca_magasin:.0%} du CA magasin {ca_magasin:,.0f} €)")
    print(f"CA pendant les semaines de diffusion : {resultat['ca_ttc_pendant_diffusion'].sum():,.0f} €")
    moy_diff = v.loc[v["en_diffusion"], "qte_vendue"].mean()
    moy_hors = v.loc[~v["en_diffusion"], "qte_vendue"].mean()
    print(f"Ventes moyennes / produit / semaine : {moy_diff:.1f} en diffusion, "
          f"{moy_hors:.1f} hors diffusion ({moy_diff / moy_hors - 1:+.0%})")
    print("Attention : écart brut, non corrigé de la saisonnalité ni des promos.")

    # ---------- 6. Exports ----------
    chemin_csv = args.out / "ventes_produits_diffusion.csv"
    resultat.to_csv(chemin_csv, sep=";", decimal=",", index=False, encoding="utf-8-sig")
    print(f"CSV : {chemin_csv} ({len(resultat)} produits)")

    top = resultat.head(args.top)
    x = range(len(top))
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar([i - 0.2 for i in x], top["qte_moy_sem_diffusion"], width=0.4, label="Semaines en diffusion")
    ax.bar([i + 0.2 for i in x], top["qte_moy_sem_hors_diffusion"], width=0.4, label="Semaines hors diffusion")
    ax.set_xticks(list(x), top["libelle"], rotation=35, ha="right")
    ax.set_ylabel("Unités vendues / semaine")
    ax.set_title(f"Top {args.top} produits diffusés (CA annuel) : ventes hebdo moyennes "
                 f"avec et sans diffusion\n{debut.date()} → {fin.date()}")
    ax.legend()
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    chemin_png = args.out / "top_produits_diffusion.png"
    fig.savefig(chemin_png, dpi=120)
    print(f"Graphique : {chemin_png}")


if __name__ == "__main__":
    main()
