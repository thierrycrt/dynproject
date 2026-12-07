"""Interface Streamlit : les mêmes chiffres que les pages HTML, consultables de façon interactive.

L'interface ne calcule rien elle-même : elle appelle les fonctions du moteur (src/dynproject),
exactement comme les scripts. Elle lit la base construite par scripts/build_star.py.
La pharmacie analysée se choisit dans la barre latérale (comme --pharmacie dans les scripts).

Lancement (depuis la racine du projet, dans le .venv) :
  pip install -e ".[app]"
  streamlit run app/app.py
"""
import sys
from pathlib import Path

try:
    import dynproject  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
import streamlit as st

from dynproject import config, pages, rupture
from dynproject.chargement import charger_etoile
from dynproject.emplacement import fiche_emplacement
from dynproject.parc import performance_parc
from dynproject.produit import fiche_produit

st.set_page_config(page_title="Dynamics — parapharmacie", layout="wide")
PERIODES = {"3 derniers mois": 13, "6 derniers mois": 26, "12 derniers mois": 52, "24 derniers mois": 104}


# ---------- Données (chargées une fois par pharmacie, gardées en mémoire par Streamlit) ----------
@st.cache_resource
def etoile_de(pharmacie: str):
    return charger_etoile(pharmacie)


def etoile():
    return etoile_de(st.session_state["pharmacie"])


@st.cache_data
def parc(pharmacie: str, nb: int, cout: float):
    return performance_parc(etoile_de(pharmacie), nb, cout)


@st.cache_data
def risques(pharmacie: str, methode: str, n_sim: int):
    return rupture.calculer_risques(rupture.charger_donnees(etoile_de(pharmacie)), n_sim=n_sim, methode=methode)


def kpis(valeurs: dict) -> None:
    """Une rangée d'indicateurs : {libellé: valeur}."""
    for col, (libelle, valeur) in zip(st.columns(len(valeurs)), valeurs.items()):
        col.metric(libelle, "—" if valeur is None else valeur)


def pct(x) -> str | None:
    return None if x is None or pd.isna(x) else f"{x:+.0f} %"


# ---------- Pages ----------
def page_rupture() -> None:
    st.header("Risque de rupture")
    c1, c2, c3 = st.columns(3)
    methode = c1.selectbox("Prévision de la demande", rupture.METHODES,
                           help="simple : niveau récent x saison (défaut) · ml : modèle de prévision")
    n_sim = c2.select_slider("Simulations par produit", [500, 1000, 2000, 5000], value=1000)
    horizon = c3.selectbox("Horizon", rupture.HORIZONS, format_func=lambda h: f"{h} jours")
    with st.spinner("Simulation en cours…"):
        res, t = risques(st.session_state["pharmacie"], methode, n_sim)
    st.caption(f"Calcul du {t['date_calcul']} · {len(res)} produits en stock évalués · "
               f"les produits déjà en rupture ne sont pas évalués")
    kpis({"Déjà en rupture": t["ruptures_actuelles"],
          f"Rupture probable ({horizon} j)": t[f"rupture_probable_{horizon}j"],
          f"À surveiller ({horizon} j)": t[f"a_surveiller_{horizon}j"]})
    niveaux = st.multiselect("Niveaux affichés", list(pages.COULEURS_RISQUE), default=["probable", "à surveiller"])
    vue = res[res[f"risque_{horizon}j"].isin(niveaux)]
    st.dataframe(
        vue[["code_produit", "libelle", "categorie", "fournisseur", "stock_actuel", "en_cours_fournisseur",
             "couverture_jours", f"proba_rupture_{horizon}j", f"risque_{horizon}j"]],
        hide_index=True, use_container_width=True,
        column_config={f"proba_rupture_{horizon}j": st.column_config.ProgressColumn(
            "Probabilité", min_value=0.0, max_value=1.0, format="percent")})


def page_produit() -> None:
    st.header("Fiche produit")
    e = etoile()
    produits = e.produits.set_index("code_produit")["libelle"]
    c1, c2 = st.columns([3, 1])
    code = c1.selectbox("Produit", produits.index, format_func=lambda c: f"{c} — {produits[c]}",
                        index=list(produits.index).index(e.produit_le_plus_diffuse()))
    nb = c2.selectbox("Période", list(PERIODES.values()), index=2,
                      format_func=lambda n: next(k for k, v in PERIODES.items() if v == n))
    f = fiche_produit(e, code, nb)
    k = f["kpi"]
    st.caption(f"{f['produit']['categorie']} · {f['produit']['marque']} · fournisseur {f['produit']['fournisseur']}")
    kpis({"Unités vendues": f"{k['qte_vendue']:,}".replace(",", " "),
          "CA TTC": f"{k['ca_ttc']:,.0f} €".replace(",", " "),
          "Diffusions": k["nb_diffusions"],
          "Écart vs référence": pct(k["ecart_reference_%"]),
          "Semaines en rupture": k["nb_semaines_rupture"]})
    serie = f["serie"][["qte_vendue", "reference"]].rename(
        columns={"qte_vendue": "Ventes", "reference": "Référence sans écran"})
    st.line_chart(serie, y_label="unités / semaine")
    if not f["diffusions"].empty:
        st.subheader("Diffusions")
        st.dataframe(f["diffusions"][["date_debut", "nb_semaines", "emplacement", "qte_vendue", "reference",
                                      "ecart_%", "promo", "rupture"]], hide_index=True, use_container_width=True)


def page_emplacement() -> None:
    st.header("Fiche emplacement")
    e = etoile()
    emp = e.emplacements.set_index("id_emplacement")["libelle"]
    id_emp = st.selectbox("Emplacement", emp.index, format_func=lambda i: f"{i} — {emp[i]}")
    f = fiche_emplacement(e, id_emp, 52)
    k = f["kpi"]
    kpis({"Produits": k["nb_produits"], "Diffusions": k["nb_diffusions"],
          "Occupation": f"{k['taux_occupation_%']} %", "Écart vs référence": pct(k["ecart_reference_%"]),
          "Gain estimé (unités)": k["gain_estime_unites"]})
    st.dataframe(f["par_produit"], hide_index=True, use_container_width=True)


def page_parc() -> None:
    st.header("Parc d'écrans")
    c1, c2 = st.columns([3, 1])
    libelle = c1.radio("Période", list(PERIODES), index=2, horizontal=True)
    cout = c2.number_input("Coût d'une semaine-produit (€)", value=config.COUT_SEMAINE_DIFFUSION, step=10.0,
                           help="Hypothèse : aucun coût d'écran dans les données")
    p = parc(st.session_state["pharmacie"], PERIODES[libelle], cout)
    k = p["kpi"]
    kpis({"CA additionnel": f"{k['ca_additionnel']:,.0f} €".replace(",", " "),
          "Évolution du CA": pct(k["evolution_ca_%"]),
          "Références en hausse": f"{k['nb_references_en_hausse']} / {k['nb_references']}",
          "Campagnes": k["nb_campagnes"]})
    st.subheader("CA additionnel par mois et par écran")
    st.bar_chart(p["mensuel"], y_label="€")
    st.subheader("Par écran")
    st.dataframe(p["par_emplacement"], hide_index=True, use_container_width=True)


PAGES = {"Risque de rupture": page_rupture, "Fiche produit": page_produit,
         "Fiche emplacement": page_emplacement, "Parc d'écrans": page_parc}
st.sidebar.selectbox("Pharmacie", config.PHARMACIES, key="pharmacie",
                     format_func=lambda c: etoile_de(c).libelle,
                     help="PH03 est la pharmacie test (chiffres réguliers) : à exclure des présentations")
choix = st.sidebar.radio("Dynamics", list(PAGES))
st.caption(etoile().libelle)
PAGES[choix]()
