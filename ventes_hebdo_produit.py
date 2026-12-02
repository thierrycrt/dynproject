"""Graphique interactif des ventes hebdomadaires d'un produit et de ses périodes de diffusion.

Produit une page HTML autonome (aucune bibliothèque à installer, s'ouvre dans n'importe
quel navigateur) : barres par semaine, bandes orange sur les passages à l'écran, ligne
pointillée « référence sans écran » et détail de la semaine au survol de la souris.

Couleur des barres :
  - semaine diffusée          : le produit passe à l'écran cette semaine-là ;
  - N semaines après          : les --apres semaines qui suivent la fin d'une diffusion ;
  - hors diffusion            : toutes les autres semaines.

Référence sans écran (estimation de ce qui se serait vendu sans diffusion) :
  demande de la même semaine l'année précédente (lissée sur 3 semaines)
  x (demande des 4 semaines avant la diffusion cette année
     / demande des 4 mêmes semaines l'année précédente)
  -> on reprend la forme saisonnière de l'an dernier, recalée au niveau actuel.
  On utilise `demande` et non `qte_vendue` pour qu'une rupture de stock l'an dernier
  ne fasse pas baisser artificiellement la référence.
  Le % affiché sur une bande = ventes de la période / référence de la période - 1.

Usage :
  py ventes_hebdo_produit.py --produit PARA0013
  py ventes_hebdo_produit.py --produit PARA0081 --nb 104 --ouvrir
"""
import argparse
import json
import webbrowser
from pathlib import Path

import pandas as pd

SEMAINE = pd.Timedelta(weeks=1)
AN = pd.Timedelta(weeks=52)  # 52 semaines = même jour de la semaine, un an avant


def lire_table(dossier: Path, nom: str) -> pd.DataFrame:
    """Lit un CSV du schéma en étoile (séparateur ; et décimale ,)."""
    return pd.read_csv(dossier / f"{nom}.csv", sep=";", decimal=",")


def semaines_diffusees(diffusions: pd.DataFrame, code: str) -> set:
    """Ensemble des lundis où le produit est à l'écran (une diffusion de 2 semaines = 2 lundis)."""
    d = diffusions[diffusions["code_produit"] == code]
    return {debut + k * SEMAINE for debut, nb in zip(d["date_debut"], d["nb_semaines"]) for k in range(nb)}


def blocs_consecutifs(semaines: list) -> list:
    """Regroupe des semaines triées en blocs de semaines qui se suivent : [[s1, s2], [s7], ...]."""
    blocs = []
    for s in semaines:
        if blocs and s - blocs[-1][-1] == SEMAINE:
            blocs[-1].append(s)
        else:
            blocs.append([s])
    return blocs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--produit", default="PARA0013", help="code produit (défaut : PARA0013)")
    parser.add_argument("--data", type=Path, default=Path("data"),
                        help="dossier des tables du schéma en étoile (défaut : data)")
    parser.add_argument("--out", type=Path, default=Path("out"), help="dossier de sortie (défaut : out)")
    parser.add_argument("--nb", type=int, default=52, help="nombre de semaines affichées (défaut : 52)")
    parser.add_argument("--apres", type=int, default=4,
                        help="nombre de semaines « après diffusion » colorées (défaut : 4)")
    parser.add_argument("--ouvrir", action="store_true", help="ouvre la page dans le navigateur")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    code = args.produit

    # ---------- 1. Chargement ----------
    ventes = lire_table(args.data, "fait_ventes_stock")
    diffusions = lire_table(args.data, "fait_diffusions")
    produits = lire_table(args.data, "dim_produit")
    if code not in set(produits["code_produit"]):
        raise SystemExit(f"Produit inconnu : {code}")
    libelle = produits.loc[produits["code_produit"] == code, "libelle"].iat[0]
    ventes["semaine"] = pd.to_datetime(ventes["semaine"])
    diffusions["date_debut"] = pd.to_datetime(diffusions["date_debut"])

    # Toute l'histoire du produit, indexée par semaine (on en a besoin pour l'année précédente)
    histo = ventes[ventes["code_produit"] == code].set_index("semaine").sort_index()
    fin = histo.index.max()
    debut = fin - (args.nb - 1) * SEMAINE
    periode = histo.loc[debut:fin].copy()

    # ---------- 2. Statut de chaque semaine ----------
    diffusees = semaines_diffusees(diffusions, code)
    blocs = blocs_consecutifs(sorted(s for s in diffusees if debut <= s <= fin))
    apres = {b[-1] + k * SEMAINE for b in blocs for k in range(1, args.apres + 1)} - diffusees
    periode["statut"] = ["diffusee" if s in diffusees else "apres" if s in apres else "hors"
                         for s in periode.index]

    # ---------- 3. Référence sans écran pour les semaines diffusées ----------
    def somme_demande(semaines):
        return histo["demande"].reindex(semaines).sum()

    periode["reference"] = None
    bandes = []
    for bloc in blocs:
        avant = [bloc[0] - k * SEMAINE for k in range(1, 5)]                # 4 semaines avant, cette année
        avant_n1 = [s - AN for s in avant]                                  # les mêmes, l'an dernier
        n1 = somme_demande(avant_n1)
        facteur = somme_demande(avant) / n1 if n1 > 0 else None
        refs = []
        for s in bloc:
            # Demande de l'an dernier lissée sur 3 semaines (s-1, s, s+1) : sur les petits volumes,
            # une seule semaine peut valoir 0 par hasard et fausser toute la référence.
            n1_lisse = histo["demande"].reindex([s - AN - SEMAINE, s - AN, s - AN + SEMAINE]).mean()
            if facteur is not None and pd.notna(n1_lisse) and n1_lisse > 0:
                ref = n1_lisse * facteur
            else:  # pas d'historique exploitable : moyenne des 4 semaines précédentes
                ref = somme_demande(avant) / 4
            refs.append(ref)
            periode.at[s, "reference"] = round(float(ref), 1)
        vendu = periode.loc[bloc, "qte_vendue"].sum()
        pct = (vendu / sum(refs) - 1) * 100 if sum(refs) > 0 else None
        bandes.append({"debut": bloc[0].strftime("%Y-%m-%d"), "fin": bloc[-1].strftime("%Y-%m-%d"),
                       "pct": None if pct is None else round(pct)})

    # ---------- 4. Données envoyées à la page ----------
    semaines = [{
        "d": s.strftime("%Y-%m-%d"),
        "q": int(r["qte_vendue"]),
        "statut": r["statut"],
        "ref": r["reference"],
        "rupture": int(r["rupture"]),
        "perdues": int(r["ventes_perdues"]),
        "promo": int(r["promo"]),
    } for s, r in periode.iterrows()]

    donnees = {"code": code, "libelle": libelle, "apres": args.apres,
               "semaines": semaines, "bandes": bandes}
    html = MODELE_HTML.replace("__DONNEES__", json.dumps(donnees, ensure_ascii=False))
    chemin = args.out / f"ventes_hebdo_{code}.html"
    chemin.write_text(html, encoding="utf-8")

    print(f"{code} {libelle} : {len(semaines)} semaines, du {debut.date()} au {fin.date()}")
    for b in bandes:
        print(f"  diffusion {b['debut']} -> {b['fin']} : {b['pct']:+d} % vs référence sans écran"
              if b["pct"] is not None else f"  diffusion {b['debut']} -> {b['fin']} : référence indisponible")
    print(f"Page : {chemin.resolve()}")
    if args.ouvrir:
        webbrowser.open(chemin.resolve().as_uri())


# Page HTML autonome : le graphique est dessiné en SVG par un petit script JavaScript.
# Les données Python y sont injectées à la place de __DONNEES__.
MODELE_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Ventes hebdomadaires et diffusions</title>
<style>
  :root { --diff:#2453c4; --apres:#7d9fe0; --hors:#cad7f1; --orange:#e8913f; --bande:#fdeedd;
          --ref:#a8442a; --texte:#1f2430; --gris:#6b7280; --grille:#eceef2; }
  body { margin:0; padding:24px; background:#f4f5f7; font-family:"Inter","Segoe UI",system-ui,sans-serif; color:var(--texte); }
  .carte { background:#fff; border-radius:10px; padding:20px 22px 12px; max-width:1200px; margin:auto; }
  .entete { display:flex; justify-content:space-between; align-items:flex-start; gap:16px; flex-wrap:wrap; }
  h1 { font-size:19px; margin:0 0 4px; }
  .sous-titre { color:var(--gris); font-size:13px; }
  .legende { display:flex; gap:18px; font-size:13px; flex-wrap:wrap; }
  .legende span { display:inline-flex; align-items:center; gap:6px; }
  .carre { width:12px; height:12px; border-radius:2px; display:inline-block; }
  .tirets { width:18px; border-top:2px dashed var(--ref); display:inline-block; }
  .info { background:#f6f7f9; border-radius:8px; padding:10px 14px; margin:14px 0 6px; font-size:13.5px; min-height:18px; }
  svg { width:100%; height:auto; display:block; }
  .barre { cursor:pointer; }
</style>
</head>
<body>
<div class="carte">
  <div class="entete">
    <div>
      <h1 id="titre">Ventes hebdomadaires et périodes de diffusion</h1>
      <div class="sous-titre" id="sous-titre"></div>
    </div>
    <div class="legende">
      <span><i class="carre" style="background:var(--diff)"></i>Semaine diffusée</span>
      <span><i class="carre" style="background:var(--apres)"></i><b id="leg-apres" style="font-weight:400"></b></span>
      <span><i class="carre" style="background:var(--hors)"></i>Hors diffusion</span>
      <span><i class="tirets"></i>Référence sans écran</span>
    </div>
  </div>
  <div class="info" id="info">Survolez une barre pour voir le détail de la semaine.</div>
  <svg id="graphique" viewBox="0 0 1150 420" role="img"></svg>
</div>

<script>
const D = __DONNEES__;
const NS = "http://www.w3.org/2000/svg";
const W = 1150, H = 420, M = {haut: 64, droite: 8, bas: 34, gauche: 40};
const couleur = {diffusee: "var(--diff)", apres: "var(--apres)", hors: "var(--hors)"};
const libStatut = {diffusee: "semaine diffusée", apres: `${D.apres} semaines après diffusion`, hors: "hors diffusion"};

document.getElementById("titre").textContent += ` — ${D.code} ${D.libelle}`;
document.getElementById("sous-titre").textContent =
  "Unités vendues par semaine · les bandes orange marquent les passages sur écran Pulse";
document.getElementById("leg-apres").textContent = `${D.apres} semaines après`;

const svg = document.getElementById("graphique");
function el(nom, attrs, parent = svg) {
  const e = document.createElementNS(NS, nom);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent.appendChild(e);
  return e;
}
const date = s => new Date(s + "T00:00:00");
const fmtJour = s => date(s).toLocaleDateString("fr-FR", {day: "numeric", month: "short", year: "numeric"});

// ---- Échelles ----
const n = D.semaines.length;
const pw = W - M.gauche - M.droite, ph = H - M.haut - M.bas;
const pas = pw / n, largeur = pas * 0.84;
const xi = i => M.gauche + i * pas;
const maxV = Math.max(...D.semaines.map(s => Math.max(s.q, s.ref ?? 0)));
const etapeY = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000].find(e => maxV / e <= 5) || 10000;
const yMax = Math.ceil(maxV / etapeY) * etapeY || 1;
const y = v => M.haut + ph * (1 - v / yMax);
const index = Object.fromEntries(D.semaines.map((s, i) => [s.d, i]));

// ---- Grille et axe Y ----
for (let v = 0; v <= yMax; v += etapeY) {
  el("line", {x1: M.gauche, x2: W - M.droite, y1: y(v), y2: y(v), stroke: "var(--grille)"});
  el("text", {x: M.gauche - 8, y: y(v) + 4, "text-anchor": "end", "font-size": 11, fill: "var(--gris)"}).textContent = v;
}

// ---- Bandes de diffusion + étiquette % ----
// Deux étages d'étiquettes : si deux diffusions sont proches, la 2e étiquette passe à l'étage
// du dessous au lieu de chevaucher la 1re.
const finEtage = [-Infinity, -Infinity];
for (const b of D.bandes) {
  const i0 = index[b.debut], i1 = index[b.fin];
  const x0 = xi(i0) - pas * 0.04, x1 = xi(i1) + pas * 0.88;
  el("rect", {x: x0, y: M.haut - 40, width: x1 - x0, height: ph + 40, fill: "var(--bande)",
              stroke: "var(--orange)", "stroke-opacity": .55});
  if (b.pct !== null) {
    const texte = (b.pct >= 0 ? "+" : "−") + Math.abs(b.pct) + " %";
    const cx = (x0 + x1) / 2, lw = texte.length * 7 + 14;
    const etage = cx - lw / 2 > finEtage[0] + 4 ? 0 : 1;
    finEtage[etage] = cx + lw / 2;
    const yh = M.haut - 34 + etage * 22;
    el("rect", {x: cx - lw / 2, y: yh, width: lw, height: 19, rx: 9.5, fill: "#fff", stroke: "var(--orange)"});
    el("text", {x: cx, y: yh + 13.5, "text-anchor": "middle", "font-size": 11.5, "font-weight": 700,
                fill: "#b4541a"}).textContent = texte;
  }
}

// ---- Barres, références et étiquettes de mois ----
const info = document.getElementById("info");
let selection = null;
let moisPrecedent = null;
D.semaines.forEach((s, i) => {
  const x = xi(i);
  const barre = el("rect", {x, y: y(s.q), width: largeur, height: Math.max(0, y(0) - y(s.q)),
                            fill: couleur[s.statut], rx: 1.5, class: "barre"});
  if (s.ref !== null)
    el("line", {x1: x - 1, x2: x + largeur + 1, y1: y(s.ref), y2: y(s.ref), stroke: "var(--ref)",
                "stroke-width": 2, "stroke-dasharray": "3 3", "pointer-events": "none"});
  // Zone de survol sur toute la hauteur : plus facile à attraper qu'une petite barre
  const zone = el("rect", {x: x - (pas - largeur) / 2, y: M.haut, width: pas, height: ph, fill: "transparent"});
  zone.addEventListener("mouseenter", () => {
    if (selection) selection.removeAttribute("stroke");
    barre.setAttribute("stroke", "#1f2430"); barre.setAttribute("stroke-width", 1.6);
    selection = barre;
    let t = `<b>Semaine du ${fmtJour(s.d)}</b> · ${s.q} unité${s.q > 1 ? "s" : ""} vendue${s.q > 1 ? "s" : ""} · ${libStatut[s.statut]}`;
    if (s.ref !== null) {
      const ecart = s.ref > 0 ? Math.round((s.q / s.ref - 1) * 100) : null;
      t += ` · référence sans écran ≈ ${s.ref}` + (ecart !== null ? ` (${ecart >= 0 ? "+" : ""}${ecart} %)` : "");
    }
    if (s.promo) t += " · <span style='color:#b4541a'>promo</span>";
    if (s.rupture) t += ` · <span style='color:#c0262d'>rupture de stock, ${s.perdues} ventes perdues</span>`;
    info.innerHTML = t;
  });
  const mois = date(s.d).getMonth();
  if (mois !== moisPrecedent) {
    el("text", {x: x + largeur / 2, y: H - 10, "text-anchor": "middle", "font-size": 11.5, fill: "var(--gris)"})
      .textContent = date(s.d).toLocaleDateString("fr-FR", {month: "short"});
    moisPrecedent = mois;
  }
});
el("line", {x1: M.gauche, x2: W - M.droite, y1: y(0), y2: y(0), stroke: "#c9ccd3"});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
