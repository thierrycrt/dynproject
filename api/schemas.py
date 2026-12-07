"""Contrat de l'API : les objets JSON échangés, décrits avec Pydantic.

Ces classes produisent le schéma OpenAPI (/openapi.json) à partir duquel les développeurs Java et Angular
génèrent leurs clients typés. Conventions :
  - noms JSON en camelCase (codeProduit, qteVendue...) : naturels en Java comme en TypeScript ;
    côté Python, les champs gardent les noms snake_case du moteur ;
  - « % » devient « Pct » (ecart_reference_% -> ecartReferencePct) ;
  - dates au format ISO 8601 (« 2026-11-16 ») -> LocalDate en Java, string en TypeScript ;
  - une valeur inconnue vaut null (jamais NaN).
"""
from datetime import date
from enum import Enum, IntEnum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class Modele(BaseModel):
    """Base de tous les objets : JSON en camelCase, construction possible avec les noms Python."""
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# ---------- Énumérations (deviennent des enum Java / des unions de chaînes TypeScript) ----------
class CodePharmacie(str, Enum):
    PH01 = "PH01"
    PH02 = "PH02"
    PH03 = "PH03"


class StatutSemaine(str, Enum):
    diffusee = "diffusee"
    apres = "apres"
    hors = "hors"


class NiveauRisque(str, Enum):
    probable = "probable"
    a_surveiller = "a_surveiller"
    faible = "faible"


class Horizon(IntEnum):
    """Horizon du risque de rupture, en jours."""
    j15 = 15
    j30 = 30
    j60 = 60


class MethodeDemande(str, Enum):
    simple = "simple"
    ml = "ml"


class StatutCalcul(str, Enum):
    en_attente = "en_attente"
    en_cours = "en_cours"
    termine = "termine"
    echec = "echec"


# ---------- Système ----------
class Sante(Modele):
    statut: str = Field(examples=["ok"])
    version: str = Field(examples=["1.0.0"])
    base_disponible: bool = Field(description="La base SQLite existe (scripts/build_star.py a été lancé)")


class Probleme(Modele):
    """Erreur au format RFC 9457 « problem details » (ProblemDetail en Spring)."""
    type: str = Field(examples=["https://dynproject/erreurs/introuvable"])
    title: str = Field(examples=["Ressource introuvable"])
    status: int = Field(examples=[404])
    detail: str = Field(examples=["Produit inconnu dans PH01 · Pharmacie du Centre : PARA9999"])


# ---------- Référentiel ----------
class Pharmacie(Modele):
    code: CodePharmacie
    nom: str = Field(examples=["Pharmacie du Centre"])
    est_test: bool = Field(description="Pharmacie de contrôle (chiffres réguliers) : à exclure des présentations")


class Produit(Modele):
    code_produit: str = Field(examples=["PARA0019"])
    libelle: str
    categorie: str
    marque: str
    code_fournisseur: str
    prix_vente_ttc: float | None = Field(description="Dernier prix de vente TTC pratiqué par la pharmacie")


class Emplacement(Modele):
    id_emplacement: str = Field(examples=["TG10"])
    libelle: str
    type_emplacement: str
    categorie: str | None


class Periode(Modele):
    debut: date = Field(description="Lundi de la première semaine")
    fin: date = Field(description="Lundi de la dernière semaine")


# ---------- Fiche produit ----------
class InfosProduit(Modele):
    libelle: str
    categorie: str
    marque: str
    fournisseur: str
    prix_vente_ttc: float | None


class KpiProduit(Modele):
    qte_vendue: int
    ca_ttc: float
    nb_diffusions: int
    nb_diffusions_tg: int
    nb_semaines_diffusion: int
    ca_pendant_diffusion: float
    qte_moy_sem_diffusion: float | None
    qte_moy_sem_hors_diffusion: float | None
    ecart_brut_pct: int | None = Field(description="Ventes moyennes en diffusion / hors diffusion - 1, en %")
    ecart_reference_pct: int | None = Field(
        description="Ventes / référence sans écran - 1, en %, semaines en rupture exclues")
    nb_semaines_diffusion_en_rupture: int
    nb_semaines_rupture: int
    ventes_perdues: int


class SemaineProduit(Modele):
    semaine: date
    demande: int
    qte_vendue: int
    ventes_perdues: int
    stock_fin: int
    ca_ttc: float
    rupture: bool
    statut: StatutSemaine
    reference: float | None = Field(description="Ventes estimées sans écran (semaines diffusées seulement)")


class BandeDiffusion(Modele):
    debut: date
    fin: date
    ecart_pct: int | None


class DiffusionProduit(Modele):
    id_diffusion: str
    id_emplacement: str
    emplacement: str | None
    type_emplacement: str | None
    campagne: str | None
    date_debut: date
    date_fin: date
    nb_semaines: int
    qte_vendue: int
    ca_ttc: float
    reference: float | None
    ecart_pct: int | None
    rupture: bool


class MoisProduit(Modele):
    mois: str = Field(examples=["2026-03"])
    nb_semaines: int
    nb_semaines_diffusion: int
    qte_vendue_total: int
    qte_vendue_avec_diffusion: int
    qte_vendue_sans_diffusion: int
    ca_ttc_total: float
    partiel: bool = Field(description="Mois incomplet (début ou fin de la période)")


class FicheProduit(Modele):
    code_pharmacie: CodePharmacie
    code_produit: str
    produit: InfosProduit
    periode: Periode
    nb_semaines: int
    kpi: KpiProduit
    serie: list[SemaineProduit]
    bandes: list[BandeDiffusion]
    diffusions: list[DiffusionProduit]
    mois: list[MoisProduit]


# ---------- Fiche emplacement ----------
class InfosEmplacement(Modele):
    libelle: str
    type: str
    categorie: str | None


class KpiEmplacement(Modele):
    nb_produits: int
    nb_diffusions: int
    nb_semaines_occupees: int
    taux_occupation_pct: int
    nb_semaines_produit: int
    qte_vendue: int
    ca_ttc: float
    ecart_brut_pct: int | None
    ecart_reference_pct: int | None
    gain_estime_unites: int | None
    nb_semaines_rupture: int
    ventes_perdues: int
    max_produits_meme_semaine: int


class ProduitSurEmplacement(Modele):
    code_produit: str
    libelle: str
    nb_diffusions: int
    nb_semaines: int
    qte_vendue: int
    ca_ttc: float
    reference: float
    ecart_reference_pct: int | None
    qte_moy_sem_hors_diffusion: float | None
    ecart_brut_pct: int | None
    nb_semaines_rupture: int
    ventes_perdues: int


class DiffusionEmplacement(DiffusionProduit):
    code_produit: str
    libelle: str
    aussi_ailleurs: bool = Field(description="Le produit était diffusé sur un autre écran la même semaine")


class FicheEmplacement(Modele):
    code_pharmacie: CodePharmacie
    id_emplacement: str
    emplacement: InfosEmplacement
    periode: Periode
    nb_semaines: int
    kpi: KpiEmplacement
    par_produit: list[ProduitSurEmplacement]
    diffusions: list[DiffusionEmplacement]


# ---------- Parc d'écrans ----------
class KpiParc(Modele):
    ca_avec_exposition: float
    ca_reference: float
    ca_additionnel: float
    evolution_ca_pct: float | None
    volume_avec_exposition: int
    volume_reference: int
    volume_additionnel: int
    evolution_volume_pct: float | None
    nb_references: int
    nb_references_en_hausse: int
    nb_campagnes: int
    nb_semaines_rupture_exclues: int
    cout_semaine: float


class PerformanceEcran(Modele):
    id_emplacement: str
    libelle: str
    type: str
    nb_campagnes: int
    nb_produits: int
    nb_semaines_produit: int
    taux_occupation_pct: int
    ca_ttc: float
    gain_moyen_pct: float | None
    ca_additionnel: float
    rentabilite: float | None = Field(description="CA additionnel / coût des semaines diffusées (coût = hypothèse)")


class GainEcran(Modele):
    id_emplacement: str
    ca_additionnel: float


class MoisParc(Modele):
    mois: str = Field(examples=["2026-03"])
    partiel: bool
    par_emplacement: list[GainEcran]


class PerformanceParc(Modele):
    code_pharmacie: CodePharmacie
    periode: Periode
    nb_semaines: int
    kpi: KpiParc
    par_emplacement: list[PerformanceEcran]
    mensuel: list[MoisParc]


# ---------- Prévisions ----------
class LignePrevision(Modele):
    code_produit: str
    libelle: str
    categorie: str
    horizon: int = Field(description="Semaines après la dernière semaine connue (1 à 4)")
    semaine_cible: date
    demande_derniere_semaine: float
    moyenne_4_semaines: float
    prevision: float = Field(description="Demande prévue (unités) pour la semaine cible")


class Previsions(Modele):
    code_pharmacie: CodePharmacie
    semaines_cibles: list[date]
    lignes: list[LignePrevision]


class EvaluationMethode(Modele):
    methode: str = Field(examples=["modèle"])
    horizon: str = Field(description="1, 2, 3, 4 ou « tous »")
    mae: float
    wape_pct: float
    biais_pct: float


class EvaluationCategorie(Modele):
    categorie: str
    mae: float
    wape_pct: float
    biais_pct: float


class ImportanceVariable(Modele):
    variable: str
    hausse_mae: float


class EvaluationPrevisions(Modele):
    code_pharmacie: CodePharmacie
    par_methode: list[EvaluationMethode]
    par_categorie: list[EvaluationCategorie]
    importance_variables: list[ImportanceVariable]


# ---------- Risque de rupture ----------
class RisqueHorizon(Modele):
    jours: int = Field(examples=[15])
    proba_rupture: float = Field(description="Probabilité de rupture avec la politique de commande habituelle")
    niveau: NiveauRisque
    proba_sans_commande: float | None = Field(description="Probabilité si plus aucune commande n'est passée")


class RisqueProduit(Modele):
    code_produit: str
    libelle: str
    categorie: str
    marque: str
    fournisseur: str
    stock_actuel: int
    en_cours_fournisseur: int
    demande_moy_jour: float
    couverture_jours: float | None
    jour_rupture_median: int | None
    horizons: list[RisqueHorizon]


class CompteurHorizon(Modele):
    jours: int
    ruptures_probables: int
    a_surveiller: int


class Compteurs(Modele):
    date_calcul: date
    methode_demande: MethodeDemande
    ruptures_actuelles: int = Field(description="Produits déjà en rupture : non évalués")
    par_horizon: list[CompteurHorizon]


class RisquesRupture(Modele):
    code_pharmacie: CodePharmacie
    compteurs: Compteurs
    produits: list[RisqueProduit]


class DemandeCalculRupture(Modele):
    methode: MethodeDemande = MethodeDemande.simple
    nb_simulations: int = Field(1000, ge=100, le=5000, description="Scénarios simulés par produit")


class CalculRupture(Modele):
    id_calcul: str
    code_pharmacie: CodePharmacie
    statut: StatutCalcul
    methode: MethodeDemande
    nb_simulations: int
    demande_le: str = Field(description="Horodatage ISO 8601 de la demande")
    termine_le: str | None
    erreur: str | None
    resultat: RisquesRupture | None = Field(description="Présent quand statut = termine")


# ---------- Lanceur de scripts ----------
class StatutExecution(str, Enum):
    en_attente = "en_attente"
    en_cours = "en_cours"
    termine = "termine"
    echec = "echec"
    interrompu = "interrompu"


class ScriptInfo(Modele):
    dossier: str = Field(examples=["scripts"])
    nom: str = Field(examples=["moy_ventes_produit"])
    chemin: str = Field(examples=["scripts/moy_ventes_produit.py"])
    titre: str = Field(description="Première ligne de la docstring du script")
    description: str
    accepte_arguments: bool
    avertissement: str | None


class AideScript(Modele):
    dossier: str
    nom: str
    accepte_arguments: bool
    texte: str = Field(description="Sortie de « python script.py -h », ou la docstring si le script n'a pas d'options")


class DemandeExecution(Modele):
    arguments: str = Field("", max_length=1000, examples=["--pharmacie PH02 --produit PARA0013"],
                           description="Arguments, écrits comme dans un terminal")


class FichierProduit(Modele):
    chemin: str = Field(description="Chemin dans out/", examples=["fiche_TG10_PH02_Pharmacie_des_Tilleuls.html"])
    taille: int = Field(description="Taille en octets")
    url: str = Field(description="URL de téléchargement (clé API requise)")


class Execution(Modele):
    id_execution: str
    script: str = Field(examples=["scripts/moy_ventes_produit.py"])
    arguments: list[str]
    statut: StatutExecution
    code_retour: int | None
    demande_le: str
    debut_le: str | None
    termine_le: str | None
    duree_s: float | None
    journal: str = Field(description="Sortie du script (stdout et stderr), au fil de l'eau ; vide dans l'historique")
    journal_tronque: bool = Field(description="Le début du journal a été coupé (au-delà de 200 000 caractères)")
    fichiers_produits: list[FichierProduit] = Field(description="Fichiers de out/ écrits pendant l'exécution")
