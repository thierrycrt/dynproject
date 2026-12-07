"""Transforme les résultats des calculs en pages HTML autonomes (aucun calcul ici).

La tuile « Couverture produits à risque » (page_tuile) suit le même principe avec le modèle
templates/tuile.html.j2, qui reçoit la variable « tuile » au lieu de « donnees ».

Principe commun aux 3 pages : un modèle Jinja2 (templates/*.html.j2) contient la mise en page et
le JavaScript qui dessine les graphiques. Python prépare un dictionnaire de données ; Jinja2 le
convertit en JSON à l'endroit marqué {{ donnees | tojson }}. La page obtenue s'ouvre dans
n'importe quel navigateur, sans serveur ni bibliothèque à installer.
"""
import os
import webbrowser
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

DOSSIER_TEMPLATES = Path(__file__).parent / "templates"

# Un seul environnement Jinja2 pour tout le module (il garde les modèles compilés en cache).
ENV = Environment(
    loader=FileSystemLoader(DOSSIER_TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),  # échappe < > & dans les {{ }} texte
    undefined=StrictUndefined,                     # variable absente -> erreur, pas un trou silencieux
    keep_trailing_newline=True,                    # garde le saut de ligne final du modèle
)
# tojson trie les clés par défaut : on garde l'ordre construit en Python (ordre des couleurs, des séries)
ENV.policies["json.dumps_kwargs"] = {"sort_keys": False, "ensure_ascii": False}

# Palette catégorielle vérifiée pour le daltonisme ; ordre fixe, jamais recyclée.
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
COULEUR_AUTRES = "#c4c9d2"


def _num(x, dec=None):
    """Nombre Python « propre » pour le JSON : None à la place de NaN, arrondi si demandé."""
    if x is None or pd.isna(x):
        return None
    return round(float(x), dec) if dec is not None else float(x)


# Couleur d'un niveau de risque de rupture (mêmes niveaux que rupture.niveau_risque)
COULEURS_RISQUE = {"probable": "#d9534f", "à surveiller": "#f0a33a", "faible": "#3fb6a8"}


def _jour(d) -> str:
    return pd.Timestamp(d).strftime("%Y-%m-%d")


@contextmanager
def _sorties_muettes():
    """Redirige temporairement la sortie standard et la sortie d'erreur vers /dev/null.

    Le navigateur lancé pendant ce temps hérite de ces sorties « muettes » et les garde :
    ses journaux internes (ex. Chrome : « Device registration failed ») n'arrivent plus
    dans le terminal. Les messages du script, eux, s'affichent normalement après.
    """
    vide = os.open(os.devnull, os.O_WRONLY)
    sauvegardes = [os.dup(1), os.dup(2)]
    try:
        os.dup2(vide, 1)
        os.dup2(vide, 2)
        yield
    finally:
        os.dup2(sauvegardes[0], 1)
        os.dup2(sauvegardes[1], 2)
        for fd in sauvegardes + [vide]:
            os.close(fd)


def ouvrir(chemin: Path) -> bool:
    """Ouvre une page dans le navigateur par défaut, sans que celui-ci écrive dans le terminal."""
    url = Path(chemin).resolve().as_uri()
    with _sorties_muettes():
        ok = webbrowser.open(url)
    if not ok:
        print(f"Navigateur introuvable : ouvrez {url}")
    return ok


def _ecrire(modele: str, donnees: dict, chemin: Path, pharmacie: str = "") -> Path:
    """pharmacie : « PH01 · Pharmacie du Centre », affiché dans le titre de la page."""
    html = ENV.get_template(modele).render(donnees=donnees, pharmacie=pharmacie)
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(html, encoding="utf-8")
    return chemin


# ---------- Fiche produit ----------
def page_produit(fiche: dict, chemin: Path, pharmacie: str = "") -> Path:
    """fiche = produit.fiche_produit(...)."""
    donnees = {
        "code": fiche["code"], "produit": fiche["produit"], "kpi": fiche["kpi"], "nb_apres": fiche["nb_apres"],
        "semaines": [{"d": _jour(s), "q": int(r["qte_vendue"]), "ca": _num(r["ca_ttc"], 2), "statut": r["statut"],
                      "ref": _num(r["reference"]), "rupture": int(r["rupture"]),
                      "perdues": int(r["ventes_perdues"]), "promo": int(r["promo"])}
                     for s, r in fiche["serie"].iterrows()],
        "bandes": [{"debut": _jour(b["debut"]), "fin": _jour(b["fin"]), "pct": b["pct"]} for b in fiche["bandes"]],
        "mois": [{"mois": str(r["mois"]), "total": int(r["qte_vendue_total"]),
                  "avec": int(r["qte_vendue_avec_diffusion"]), "sans": int(r["qte_vendue_sans_diffusion"]),
                  "ca": _num(r["ca_ttc_total"], 2), "nb_sem": int(r["nb_semaines"]),
                  "nb_sem_diff": int(r["nb_semaines_diffusion"]), "partiel": bool(r["partiel"])}
                 for _, r in fiche["mois"].iterrows()],
        "diffusions": [{"debut": _jour(r["date_debut"]), "fin": _jour(r["date_fin"]), "nb_sem": int(r["nb_semaines"]),
                        "emplacement": r["emplacement"], "campagne": r["campagne"], "vendu": int(r["qte_vendue"]),
                        "ref": _num(r["reference"]), "ecart": None if pd.isna(r["ecart_%"]) else int(r["ecart_%"]),
                        "promo": bool(r["promo"]), "rupture": bool(r["rupture"]),
                        "vitrine": r["type_emplacement"] == "Vitrine"}
                       for _, r in fiche["diffusions"].iterrows()],
    }
    return _ecrire("fiche_produit.html.j2", donnees, chemin, pharmacie)


# ---------- Fiche emplacement ----------
def page_emplacement(fiche: dict, chemin: Path, pharmacie: str = "") -> Path:
    """fiche = emplacement.fiche_emplacement(...)."""
    debut, fin = fiche["periode"]
    pp, sem, diff = fiche["par_produit"], fiche["semaines"], fiche["diffusions"]
    ordre = list(pp["code_produit"])                     # ordre des couleurs = ordre du graphique par produit
    libelles = dict(zip(pp["code_produit"], pp["libelle"]))
    semaines = []
    for s in fiche["ref_hebdo"].index:
        presents = sem[sem["semaine"] == s].sort_values("code_produit", key=lambda c: c.map(ordre.index)) \
            if len(sem) else sem
        semaines.append({"d": _jour(s), "ref": _num(fiche["ref_hebdo"].get(s), 1),
                         "produits": [{"code": r["code_produit"], "libelle": libelles[r["code_produit"]],
                                       "q": int(r["qte_vendue"]), "rupture": bool(r["rupture"])}
                                      for _, r in presents.iterrows()]})
    donnees = {
        "id": fiche["id_emplacement"], "emplacement": fiche["emplacement"], "nb": fiche["nb"],
        "debut": _jour(debut), "fin": _jour(fin), "kpi": fiche["kpi"], "semaines": semaines,
        "produits": [{"code": r["code_produit"], "libelle": r["libelle"], "nb_diffusions": int(r["nb_diffusions"]),
                      "nb_semaines": int(r["nb_semaines"]), "vendu": int(r["qte_vendue"]), "ca": _num(r["ca_ttc"], 2),
                      "ref": _num(r["reference"], 1),
                      "ecart": None if pd.isna(r["ecart_reference_%"]) else int(r["ecart_reference_%"]),
                      "moy_hors": _num(r["qte_moy_sem_hors_diffusion"], 1),
                      "ecart_brut": None if pd.isna(r["ecart_brut_%"]) else int(r["ecart_brut_%"]),
                      "ruptures": int(r["nb_semaines_rupture"]), "perdues": int(r["ventes_perdues"]),
                      "promo": bool(r["promo_toutes_semaines"])} for _, r in pp.iterrows()],
        "diffusions": [] if diff.empty else [
            {"debut": _jour(r["date_debut"]), "fin": _jour(r["date_fin"]), "nb_sem": int(r["nb_semaines"]),
             "code": r["code_produit"], "libelle": r["libelle"], "campagne": r["campagne"],
             "vendu": int(r["qte_vendue"]), "ref": _num(r["reference"]),
             "ecart": None if pd.isna(r["ecart_%"]) else int(r["ecart_%"]),
             "promo": bool(r["promo"]), "rupture": bool(r["rupture"]), "ailleurs": bool(r["aussi_ailleurs"])}
            for _, r in diff.iterrows()],
    }
    return _ecrire("fiche_emplacement.html.j2", donnees, chemin, pharmacie)


# ---------- Tout le parc ----------
def page_parc(perfs: list, chemin: Path, periode_defaut: int = 52, pharmacie: str = "") -> Path:
    """perfs = liste de (libellé de période, parc.performance_parc(...)).

    Toutes les périodes sont embarquées : le sélecteur de la page bascule sans recalcul.
    La couleur d'un écran est fixée par son rang sur la période par défaut et ne change plus
    quand on change de période (la couleur suit l'écran, pas son classement).
    """
    ref = next((p for _, p in perfs if p["nb"] == periode_defaut), perfs[0][1])
    top = list(ref["par_emplacement"]["id_emplacement"][:len(PALETTE)])
    periodes = []
    for libelle, p in perfs:
        debut, fin = p["periode"]
        periodes.append({
            "libelle": libelle, "defaut": p["nb"] == periode_defaut, "debut": _jour(debut),
            "fin_jour": _jour(fin + pd.Timedelta(days=6)),          # dimanche de la dernière semaine
            "kpi": p["kpi"],
            "emplacements": [{"id": r["id_emplacement"], "libelle": r["libelle"], "type": r["type"],
                              "nb_campagnes": int(r["nb_campagnes"]), "nb_produits": int(r["nb_produits"]),
                              "nb_semaines_produit": int(r["nb_semaines_produit"]),
                              "occupation": int(r["taux_occupation_%"]), "ca_ttc": _num(r["ca_ttc"], 2),
                              "gain_moyen": _num(r["gain_moyen_%"], 1), "ca_additionnel": _num(r["ca_additionnel"], 2),
                              "rentabilite": _num(r["rentabilite"], 2)} for _, r in p["par_emplacement"].iterrows()],
            "mois": [{"mois": m, "partiel": m in p["mois_partiels"],
                      "valeurs": {e: round(float(v), 2) for e, v in ligne.items() if abs(v) >= 0.005}}
                     for m, ligne in p["mensuel"].iterrows()],
        })
    donnees = {"periodes": periodes, "couleurs": dict(zip(top, PALETTE)), "couleur_autres": COULEUR_AUTRES,
               "ordre_series": top + ["AUTRES"]}
    return _ecrire("ventes_tgs.html.j2", donnees, chemin, pharmacie)


# ---------- Tuile « Couverture produits à risque » ----------
def page_tuile(selection: pd.DataFrame, chemin: Path, horizon: int, compteurs: dict, pharmacie: str = "") -> Path:
    """selection = rupture.selection_tuile(...) ; compteurs = les tuiles de rupture.calculer_risques(...)."""
    lignes = []
    for _, p in selection.iterrows():
        proba = int(p[f"proba_rupture_{horizon}j"] * 100)     # tronqué : 99,5 % -> 99 %
        jours = p["couverture_jours"]
        lignes.append({
            "libelle": p["libelle"],
            "detail": f"{p['code_produit']} · {proba} %",
            "valeur": "0" if pd.isna(jours) or jours < 1 else f"{jours:.0f}",
            "unite": "j",
            "couleur": COULEURS_RISQUE[p[f"risque_{horizon}j"]],
            "infobulle": (f"Stock {p['stock_actuel']} · en-cours {p['en_cours_fournisseur']} · "
                          f"risque {proba} % à {horizon} j"),
        })
    date_calcul = pd.Timestamp(compteurs["date_calcul"]).strftime("%d/%m/%Y")
    tuile = {
        "titre": "Couverture produits à risque" + (f" — {pharmacie}" if pharmacie else ""),
        "sous_titre": (f"Jours de stock restants · risque à {horizon} j · calcul du {date_calcul} · "
                       f"{compteurs[f'rupture_probable_{horizon}j']} probable(s), "
                       f"{compteurs[f'a_surveiller_{horizon}j']} à surveiller · "
                       f"{compteurs['ruptures_actuelles']} déjà en rupture (non affichés)"),
        "lignes": lignes,
        "legende": [{"libelle": niveau, "couleur": c} for niveau, c in COULEURS_RISQUE.items()],
    }
    html = ENV.get_template("tuile.html.j2").render(tuile=tuile)
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(html, encoding="utf-8")
    return chemin
