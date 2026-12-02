"""Ventes par mois ou par semaine pour chaque produit diffusé, avec et sans diffusion.

Lit les tables du schéma en étoile (build_star.py) et, sur les N dernières périodes
des données (mois complets ou semaines) :
  - repère les produits qui ont eu au moins une diffusion (tête de gondole ou vitrine) ;
  - sépare, pour chaque produit et chaque période, les ventes des semaines EN diffusion
    et celles des semaines SANS diffusion (quantité et CA TTC) ;
  - trace des graphiques en barres empilées : sans diffusion (bas) + avec diffusion (haut).

En mode mois, une semaine est rattachée au mois de son lundi (colonne `semaine`).
En mode semaine, chaque barre est une semaine : elle est donc soit entièrement
« avec diffusion », soit entièrement « sans diffusion ».

Sorties (dossier --out, préfixe ventes_mensuelles_ ou ventes_hebdo_) :
  <prefixe>diffusion.csv        1 ligne = produit x période, colonnes avec / sans diffusion
  <prefixe>global.png           tous les produits diffusés cumulés
  <prefixe>par_produit.png      1 petit graphique par produit (top --top ou --produits)

Usage :
  py ventes_mensuelles_diffusion.py                                 (12 derniers mois)
  py ventes_mensuelles_diffusion.py --affichage semaine             (52 dernières semaines)
  py ventes_mensuelles_diffusion.py --affichage semaine --nb 26 --produits PARA0013 PARA0085
  py ventes_mensuelles_diffusion.py --mesure ca_ttc --top 16
"""
import argparse
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

COULEUR_SANS = "#9fb7d4"  # semaines sans diffusion
COULEUR_AVEC = "#d9480f"  # semaines en diffusion

# Réglages propres à chaque mode d'affichage
MODES = {
    "mois":    {"nb_defaut": 12, "prefixe": "ventes_mensuelles_", "nom": "mensuelles",
                "libelle_periode": "mois complets"},
    "semaine": {"nb_defaut": 52, "prefixe": "ventes_hebdo_", "nom": "hebdomadaires",
                "libelle_periode": "semaines"},
}


def lire_table(dossier: Path, nom: str) -> pd.DataFrame:
    """Lit un CSV du schéma en étoile (séparateur ; et décimale ,)."""
    return pd.read_csv(dossier / f"{nom}.csv", sep=";", decimal=",")


def semaines_en_diffusion(diffusions: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par (semaine, produit) diffusé : une diffusion de 2 semaines donne 2 lignes."""
    d = diffusions.loc[diffusions.index.repeat(diffusions["nb_semaines"])].copy()
    rang = d.groupby(level=0).cumcount()
    d["semaine"] = d["date_debut"] + pd.to_timedelta(rang * 7, unit="D")
    return d[["semaine", "code_produit"]].drop_duplicates().assign(diffuse=True)


def dernier_mois_complet(derniere_semaine: pd.Timestamp) -> pd.Period:
    """Si la semaine suivante tombe encore dans le même mois, ce mois n'est pas terminé."""
    mois = derniere_semaine.to_period("M")
    semaine_suivante = derniere_semaine + pd.DateOffset(weeks=1)
    return mois - 1 if semaine_suivante.to_period("M") == mois else mois


def ajouter_periode(ventes: pd.DataFrame, affichage: str, nb: int):
    """Ajoute la colonne `periode` (début du mois ou lundi de la semaine) et filtre les nb dernières.

    Retourne (ventes filtrées, texte décrivant la période).
    """
    if affichage == "mois":
        fin = dernier_mois_complet(ventes["semaine"].max())
        debut = fin - (nb - 1)
        mois = ventes["semaine"].dt.to_period("M")
        ventes = ventes[mois.between(debut, fin)].copy()
        ventes["periode"] = ventes["semaine"].dt.to_period("M").dt.to_timestamp()
        return ventes, f"{debut} à {fin}"
    # semaine : toutes les semaines des données sont complètes (1 ligne = 1 semaine)
    fin = ventes["semaine"].max()
    debut = fin - pd.DateOffset(weeks=nb - 1)
    ventes = ventes[ventes["semaine"].between(debut, fin)].copy()
    ventes["periode"] = ventes["semaine"]
    return ventes, f"semaines du {debut.date()} au {fin.date()}"


def etiquette(periode: pd.Timestamp, affichage: str) -> str:
    """Texte sous chaque barre : 03/26 pour un mois, S12/26 (semaine ISO) pour une semaine."""
    if affichage == "mois":
        return periode.strftime("%m/%y")
    annee, num, _ = periode.isocalendar()
    return f"S{num:02d}/{annee % 100:02d}"


def barres_empilees(ax, donnees: pd.DataFrame, mesure: str, titre: str,
                    affichage: str, max_etiquettes: int = 13) -> None:
    """Barres empilées par période : sans diffusion en bas, avec diffusion au-dessus."""
    x = list(range(len(donnees)))
    sans = donnees[f"{mesure}_sans_diffusion"]
    avec = donnees[f"{mesure}_avec_diffusion"]
    largeur = 0.8 if affichage == "mois" else 1.0  # barres jointives en hebdo, plus lisible
    ax.bar(x, sans, width=largeur, color=COULEUR_SANS, label="Sans diffusion")
    ax.bar(x, avec, width=largeur, bottom=sans, color=COULEUR_AVEC, label="Avec diffusion")
    # En hebdo il y a trop de barres pour tout étiqueter : on n'affiche qu'une étiquette sur `pas`
    pas = max(1, math.ceil(len(x) / max_etiquettes))
    ax.set_xticks(x[::pas], [etiquette(p, affichage) for p in donnees["periode"]][::pas],
                  rotation=90, fontsize=7)
    ax.set_title(titre, fontsize=9)
    ax.tick_params(axis="y", labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=Path("data"),
                        help="dossier des tables du schéma en étoile (défaut : data)")
    parser.add_argument("--out", type=Path, default=Path("out"),
                        help="dossier de sortie (défaut : out)")
    parser.add_argument("--affichage", choices=list(MODES), default="mois",
                        help="regroupement des ventes : mois ou semaine (défaut : mois)")
    parser.add_argument("--nb", type=int, default=None,
                        help="nombre de périodes analysées (défaut : 12 en mois, 52 en semaine)")
    parser.add_argument("--produits", nargs="*", default=None,
                        help="codes produit à afficher (ex. PARA0013 PARA0024)")
    parser.add_argument("--top", type=int, default=12,
                        help="sans --produits : nombre de produits (meilleures ventes) à afficher (défaut : 12)")
    parser.add_argument("--mesure", choices=["qte_vendue", "ca_ttc"], default="qte_vendue",
                        help="valeur affichée dans les graphiques (défaut : qte_vendue)")
    args = parser.parse_args()
    mode = MODES[args.affichage]
    nb = args.nb or mode["nb_defaut"]
    prefixe = mode["prefixe"]
    args.out.mkdir(parents=True, exist_ok=True)
    unite = "unités vendues" if args.mesure == "qte_vendue" else "CA TTC (€)"

    # ---------- 1. Chargement ----------
    ventes = lire_table(args.data, "fait_ventes_stock")
    diffusions = lire_table(args.data, "fait_diffusions")
    produits = lire_table(args.data, "dim_produit")
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])

    # ---------- 2. Période : les N derniers mois complets ou les N dernières semaines ----------
    ventes, texte_periode = ajouter_periode(ventes, args.affichage, nb)
    print(f"Affichage par {args.affichage} : {texte_periode} ({nb} {mode['libelle_periode']})")

    # ---------- 3. Chaque semaine de vente : en diffusion ou non ? ----------
    sem_diff = semaines_en_diffusion(diffusions)
    ventes = ventes.merge(sem_diff, on=["semaine", "code_produit"], how="left")
    ventes["diffuse"] = ventes["diffuse"].notna()

    codes_diffuses = ventes.loc[ventes["diffuse"], "code_produit"].unique()
    ventes = ventes[ventes["code_produit"].isin(codes_diffuses)]
    print(f"Produits diffusés sur la période : {len(codes_diffuses)}")

    # ---------- 4. Agrégation produit x période x (avec / sans diffusion) ----------
    agg = (ventes.groupby(["code_produit", "periode", "diffuse"])
           .agg(qte_vendue=("qte_vendue", "sum"), ca_ttc=("ca_ttc", "sum"), nb_semaines=("semaine", "count"))
           .unstack("diffuse", fill_value=0))
    # Colonnes à plat : (qte_vendue, True) -> qte_vendue_avec_diffusion
    agg.columns = [f"{mesure}_{'avec' if diffuse else 'sans'}_diffusion" for mesure, diffuse in agg.columns]
    for col in ["qte_vendue", "ca_ttc", "nb_semaines"]:  # au cas où une modalité n'existe jamais
        for suffixe in ["avec", "sans"]:
            if f"{col}_{suffixe}_diffusion" not in agg:
                agg[f"{col}_{suffixe}_diffusion"] = 0
    agg["qte_vendue_total"] = agg["qte_vendue_avec_diffusion"] + agg["qte_vendue_sans_diffusion"]
    agg["ca_ttc_total"] = agg["ca_ttc_avec_diffusion"] + agg["ca_ttc_sans_diffusion"]
    detail = (agg.reset_index()
              .merge(produits[["code_produit", "libelle", "categorie"]], on="code_produit"))
    detail = detail[[
        "code_produit", "libelle", "categorie", "periode",
        "nb_semaines_sans_diffusion", "nb_semaines_avec_diffusion",
        "qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion", "qte_vendue_total",
        "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion", "ca_ttc_total",
    ]]
    ca_cols = ["ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion", "ca_ttc_total"]
    detail[ca_cols] = detail[ca_cols].round(2)

    # ---------- 5. Synthèse console ----------
    total = detail[["qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion",
                    "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion"]].sum()
    print(f"Total sans diffusion : {total['qte_vendue_sans_diffusion']:,.0f} unités, "
          f"{total['ca_ttc_sans_diffusion']:,.0f} € TTC")
    print(f"Total avec diffusion : {total['qte_vendue_avec_diffusion']:,.0f} unités, "
          f"{total['ca_ttc_avec_diffusion']:,.0f} € TTC")

    global_periode = (detail.groupby("periode")[[
        "nb_semaines_avec_diffusion", "qte_vendue_sans_diffusion", "qte_vendue_avec_diffusion",
        "ca_ttc_sans_diffusion", "ca_ttc_avec_diffusion"]].sum().reset_index())
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 200)
    print(f"\nTous produits diffusés, par {args.affichage} "
          f"(nb_semaines_avec_diffusion = nombre de couples produit x semaine diffusés) :\n")
    print(global_periode.assign(periode=[etiquette(p, args.affichage) for p in global_periode["periode"]])
          .round(0).to_string(index=False))

    # ---------- 6. Export CSV ----------
    format_date = "%Y-%m" if args.affichage == "mois" else "%Y-%m-%d"
    detail.assign(periode=detail["periode"].dt.strftime(format_date)).to_csv(
        args.out / f"{prefixe}diffusion.csv", sep=";", decimal=",", index=False, encoding="utf-8-sig")

    # ---------- 7. Graphique global ----------
    fig, ax = plt.subplots(figsize=(11 if args.affichage == "mois" else 14, 5))
    barres_empilees(ax, global_periode, args.mesure,
                    f"Ventes {mode['nom']} des {len(codes_diffuses)} produits diffusés, "
                    f"avec et sans diffusion ({texte_periode})",
                    args.affichage, max_etiquettes=26)
    ax.title.set_fontsize(12)
    ax.tick_params(axis="x", labelsize=9)
    ax.set_ylabel(unite)
    ax.legend()
    fig.tight_layout()
    fig.savefig(args.out / f"{prefixe}global.png", dpi=130)
    plt.close(fig)

    # ---------- 8. Un petit graphique par produit ----------
    if args.produits:
        selection = [c for c in args.produits if c in set(codes_diffuses)]
        absents = sorted(set(args.produits) - set(selection))
        if absents:
            print(f"Ignorés (pas diffusés sur la période ou inconnus) : {', '.join(absents)}")
    else:
        selection = (detail.groupby("code_produit")[f"{args.mesure}_total"].sum()
                     .nlargest(args.top).index.tolist())
    if not selection:
        raise SystemExit("Aucun produit à afficher.")

    ncols = min(4, len(selection))
    nrows = math.ceil(len(selection) / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4 * ncols, 3 * nrows), squeeze=False)
    for ax, code in zip(axes.flat, selection):
        d = detail[detail["code_produit"] == code]
        barres_empilees(ax, d, args.mesure, f"{code} {d['libelle'].iat[0][:28]}", args.affichage)
    for ax in list(axes.flat)[len(selection):]:
        ax.set_visible(False)  # cases vides de la grille
    handles, labels = axes.flat[0].get_legend_handles_labels()
    # Légende en bas et titre sur 2 lignes : rien ne se chevauche, même avec 1 ou 2 colonnes
    fig.legend(handles, labels, loc="lower center", ncols=2)
    fig.suptitle(f"Ventes {mode['nom']} par produit, avec et sans diffusion\n{unite} — {texte_periode}",
                 x=0.01, ha="left", fontsize=11)
    marge_haut = 1 - 0.55 / (3 * nrows)   # ~0,55 pouce réservé au titre
    marge_bas = 0.4 / (3 * nrows)         # ~0,4 pouce réservé à la légende
    fig.tight_layout(rect=(0, marge_bas, 1, marge_haut))
    fig.savefig(args.out / f"{prefixe}par_produit.png", dpi=130)
    plt.close(fig)

    print(f"\nFichiers écrits dans le dossier {args.out} :")
    for suffixe in ["diffusion.csv", "global.png", "par_produit.png"]:
        print(f"  {prefixe}{suffixe}")


if __name__ == "__main__":
    main()
