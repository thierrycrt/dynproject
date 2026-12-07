"""Couche service : appelle le moteur (src/dynproject) et met ses résultats au format de l'API (schemas.py).

Aucun calcul métier ici : les chiffres sont ceux des pages HTML et de l'interface Streamlit.
Ce module ne dépend pas de FastAPI : il se teste seul (tests/test_api_services.py).
"""
import json
from functools import lru_cache

import pandas as pd

from dynproject import config, rupture
from dynproject.chargement import Etoile, charger_etoile
from dynproject.emplacement import fiche_emplacement
from dynproject.parc import performance_parc
from dynproject.produit import fiche_produit

from . import schemas as s

PHARMACIE_TEST = "PH03"
DOSSIER_PREVISION = config.DOSSIER_OUT / "prevision"
DOSSIER_RUPTURE = config.DOSSIER_OUT / "rupture"
NIVEAUX = {"probable": "probable", "à surveiller": "a_surveiller", "faible": "faible"}


class Introuvable(KeyError):
    """Pharmacie, produit ou emplacement inconnu -> 404."""


class ResultatsAbsents(FileNotFoundError):
    """Le script qui produit ces résultats n'a pas encore été lancé -> 404 avec la commande à lancer."""


# ---------- Outils de conversion ----------
def _valeur(v):
    """Valeur pandas/numpy -> valeur JSON : NaN -> None, Timestamp -> date, numpy -> Python."""
    if v is None:
        return None
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, pd.Period):
        return str(v)
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v.item() if hasattr(v, "item") else v


def _cles(d: dict) -> dict:
    """Clés du moteur -> noms des champs Python : « ecart_reference_% » -> « ecart_reference_pct »."""
    return {k.replace("_%", "_pct").replace("%", "pct").lower(): _valeur(v) for k, v in d.items()}


def _lignes(df: pd.DataFrame) -> list[dict]:
    return [] if df is None or df.empty else [_cles(r) for r in df.to_dict("records")]


def _lire_csv(chemin) -> pd.DataFrame:
    return pd.read_csv(chemin, sep=config.CSV_SEP, decimal=config.CSV_DECIMAL, encoding="utf-8-sig")


# ---------- Données en mémoire (une Etoile par pharmacie, chargée au premier appel) ----------
def base_disponible() -> bool:
    return config.BASE_DONNEES.exists()


@lru_cache(maxsize=len(config.PHARMACIES))
def etoile(code_pharmacie: str) -> Etoile:
    return charger_etoile(code_pharmacie)


def vider_cache() -> None:
    """À appeler après un nouveau build_star.py, pour relire la base sans redémarrer l'API."""
    etoile.cache_clear()
    _parc.cache_clear()


# ---------- Référentiel ----------
def pharmacies() -> list[s.Pharmacie]:
    t = pd.DataFrame()
    if base_disponible():
        from dynproject.chargement import lire_table
        t = lire_table("dim_pharmacie")
    noms = dict(zip(t["code_pharmacie"], t["nom"])) if len(t) else {}
    return [s.Pharmacie(code=c, nom=noms.get(c, c), est_test=c == PHARMACIE_TEST) for c in config.PHARMACIES]


def produits(code_pharmacie: str, categorie: str | None = None) -> list[s.Produit]:
    p = etoile(code_pharmacie).produits
    if categorie:
        p = p[p["categorie"].str.casefold() == categorie.casefold()]
    return [s.Produit(**r) for r in _lignes(p[["code_produit", "libelle", "categorie", "marque",
                                                "code_fournisseur", "prix_vente_ttc"]])]


def emplacements(code_pharmacie: str) -> list[s.Emplacement]:
    e = etoile(code_pharmacie).emplacements
    return [s.Emplacement(**r) for r in _lignes(e[["id_emplacement", "libelle", "type_emplacement", "categorie"]])]


# ---------- Fiches ----------
def _periode(serie_index) -> s.Periode:
    return s.Periode(debut=serie_index.min().date(), fin=serie_index.max().date())


def fiche_de_produit(code_pharmacie: str, code_produit: str, nb_semaines: int) -> s.FicheProduit:
    e = etoile(code_pharmacie)
    try:
        f = fiche_produit(e, code_produit, nb_semaines)
    except KeyError as err:
        raise Introuvable(err.args[0] if err.args else code_produit) from err
    serie = f["serie"].reset_index()
    serie["rupture"] = serie["rupture"].astype(bool)
    return s.FicheProduit(
        code_pharmacie=code_pharmacie, code_produit=code_produit,
        produit=s.InfosProduit(**_cles(f["produit"])),
        periode=_periode(f["serie"].index), nb_semaines=nb_semaines,
        kpi=s.KpiProduit(**_cles(f["kpi"])),
        serie=[s.SemaineProduit(**r) for r in _lignes(serie)],
        bandes=[s.BandeDiffusion(debut=b["debut"].date(), fin=b["fin"].date(), ecart_pct=b["pct"])
                for b in f["bandes"]],
        diffusions=[s.DiffusionProduit(**r) for r in _lignes(f["diffusions"])],
        mois=[s.MoisProduit(**r) for r in _lignes(f["mois"])],
    )


def fiche_d_emplacement(code_pharmacie: str, id_emplacement: str, nb_semaines: int) -> s.FicheEmplacement:
    e = etoile(code_pharmacie)
    try:
        f = fiche_emplacement(e, id_emplacement, nb_semaines)
    except KeyError as err:
        raise Introuvable(err.args[0] if err.args else id_emplacement) from err
    debut, fin = f["periode"]
    return s.FicheEmplacement(
        code_pharmacie=code_pharmacie, id_emplacement=id_emplacement,
        emplacement=s.InfosEmplacement(**_cles(f["emplacement"])),
        periode=s.Periode(debut=debut.date(), fin=fin.date()), nb_semaines=nb_semaines,
        kpi=s.KpiEmplacement(**_cles(f["kpi"])),
        par_produit=[s.ProduitSurEmplacement(**r) for r in _lignes(f["par_produit"])],
        diffusions=[s.DiffusionEmplacement(**r) for r in _lignes(f["diffusions"])],
    )


@lru_cache(maxsize=32)
def _parc(code_pharmacie: str, nb_semaines: int, cout_semaine: float) -> s.PerformanceParc:
    p = performance_parc(etoile(code_pharmacie), nb_semaines, cout_semaine)
    debut, fin = p["periode"]
    mensuel = [s.MoisParc(mois=str(mois), partiel=str(mois) in p["mois_partiels"],
                          par_emplacement=[s.GainEcran(id_emplacement=str(e), ca_additionnel=float(v))
                                           for e, v in ligne.items()])
               for mois, ligne in p["mensuel"].iterrows()]
    return s.PerformanceParc(
        code_pharmacie=code_pharmacie, periode=s.Periode(debut=debut.date(), fin=fin.date()),
        nb_semaines=nb_semaines, kpi=s.KpiParc(**_cles(p["kpi"])),
        par_emplacement=[s.PerformanceEcran(**r) for r in _lignes(p["par_emplacement"])], mensuel=mensuel)


def parc(code_pharmacie: str, nb_semaines: int, cout_semaine: float) -> s.PerformanceParc:
    """Le calcul du parc prend 1 à 2 s : le résultat est gardé en mémoire par jeu de paramètres."""
    return _parc(code_pharmacie, nb_semaines, float(cout_semaine))


# ---------- Prévisions (fichiers écrits par scripts/predic_ventes.py) ----------
def _fichier_prevision(prefixe: str, code_pharmacie: str):
    chemin = DOSSIER_PREVISION / f"{prefixe}_{etoile(code_pharmacie).suffixe}.csv"
    if not chemin.exists():
        raise ResultatsAbsents(f"{chemin.name} introuvable. Lancez : "
                               f"python scripts/predic_ventes.py --pharmacie {code_pharmacie}")
    return chemin


def previsions(code_pharmacie: str, code_produit: str | None = None,
               categorie: str | None = None) -> s.Previsions:
    t = _lire_csv(_fichier_prevision("previsions", code_pharmacie))
    t["semaine_cible"] = pd.to_datetime(t["semaine_cible"])
    if code_produit:
        t = t[t["code_produit"] == code_produit]
        if t.empty:
            raise Introuvable(f"Aucune prévision pour le produit {code_produit} dans {code_pharmacie}")
    if categorie:
        t = t[t["categorie"].str.casefold() == categorie.casefold()]
    return s.Previsions(code_pharmacie=code_pharmacie,
                        semaines_cibles=sorted({d.date() for d in t["semaine_cible"]}),
                        lignes=[s.LignePrevision(**r) for r in _lignes(t)])


def evaluation_previsions(code_pharmacie: str) -> s.EvaluationPrevisions:
    ev = _lire_csv(_fichier_prevision("evaluation", code_pharmacie)).astype({"horizon": str})
    cat = _lire_csv(_fichier_prevision("evaluation_categories", code_pharmacie))
    try:
        imp = _lire_csv(_fichier_prevision("importance_variables", code_pharmacie))
    except ResultatsAbsents:              # absent si predic_ventes.py a été lancé avec --rapide
        imp = pd.DataFrame(columns=["variable", "hausse_MAE"])
    return s.EvaluationPrevisions(
        code_pharmacie=code_pharmacie,
        par_methode=[s.EvaluationMethode(**r) for r in _lignes(ev)],
        par_categorie=[s.EvaluationCategorie(**r) for r in _lignes(cat)],
        importance_variables=[s.ImportanceVariable(**r) for r in _lignes(imp)])


# ---------- Risque de rupture ----------
def _mettre_en_forme_risques(code_pharmacie: str, res: pd.DataFrame, tuiles: dict,
                             horizon: int | None = None, niveaux: list[str] | None = None) -> s.RisquesRupture:
    """Résultats de rupture.calculer_risques (ou des fichiers out/rupture) -> objet de l'API."""
    produits_ = []
    for r in res.to_dict("records"):
        horizons = [s.RisqueHorizon(
            jours=h, proba_rupture=float(r[f"proba_rupture_{h}j"]), niveau=NIVEAUX[r[f"risque_{h}j"]],
            proba_sans_commande=_valeur(r.get(f"proba_sans_commande_{h}j")))
            for h in rupture.HORIZONS]
        if niveaux and horizon and next(x for x in horizons if x.jours == horizon).niveau.value not in niveaux:
            continue
        produits_.append(s.RisqueProduit(
            **{k: _valeur(r[k]) for k in ("code_produit", "libelle", "categorie", "marque", "fournisseur",
                                          "stock_actuel", "en_cours_fournisseur", "demande_moy_jour",
                                          "couverture_jours", "jour_rupture_median")},
            horizons=horizons))
    if horizon:   # du plus au moins risqué à l'horizon demandé, à égalité la plus faible couverture
        produits_.sort(key=lambda p: (-next(x for x in p.horizons if x.jours == horizon).proba_rupture,
                                      p.couverture_jours if p.couverture_jours is not None else float("inf")))
    compteurs = s.Compteurs(
        date_calcul=tuiles["date_calcul"], methode_demande=tuiles["methode_demande"],
        ruptures_actuelles=tuiles["ruptures_actuelles"],
        par_horizon=[s.CompteurHorizon(jours=h, ruptures_probables=tuiles[f"rupture_probable_{h}j"],
                                       a_surveiller=tuiles[f"a_surveiller_{h}j"]) for h in rupture.HORIZONS])
    return s.RisquesRupture(code_pharmacie=code_pharmacie, compteurs=compteurs, produits=produits_)


def risques_enregistres(code_pharmacie: str, horizon: int | None = None,
                        niveaux: list[str] | None = None) -> s.RisquesRupture:
    """Les derniers résultats écrits par scripts/risque_rupture.py (lecture instantanée)."""
    suffixe = etoile(code_pharmacie).suffixe
    csv = DOSSIER_RUPTURE / f"risques_rupture_{suffixe}.csv"
    js = DOSSIER_RUPTURE / f"risques_rupture_tuiles_{suffixe}.json"
    if not csv.exists() or not js.exists():
        raise ResultatsAbsents(f"{csv.name} introuvable. Lancez : python scripts/risque_rupture.py "
                               f"--pharmacie {code_pharmacie}, ou demandez un calcul (POST .../ruptures/calculs)")
    return _mettre_en_forme_risques(code_pharmacie, _lire_csv(csv), json.loads(js.read_text(encoding="utf-8")),
                                    horizon, niveaux)


def calculer_risques(code_pharmacie: str, methode: str, nb_simulations: int) -> s.RisquesRupture:
    """Nouveau calcul Monte-Carlo (plusieurs secondes à quelques minutes) : lancé en tâche de fond."""
    res, tuiles = rupture.calculer_risques(rupture.charger_donnees(etoile(code_pharmacie)),
                                           n_sim=nb_simulations, methode=methode)
    return _mettre_en_forme_risques(code_pharmacie, res, tuiles)
