"""Tests du suivi MLflow (src/dynproject/suivi.py) : désactivable, sans effet sur les calculs, runs complets."""
import pytest

from dynproject import suivi


def test_noms_acceptes_par_mlflow():
    assert suivi.nom_valide("WAPE_%") == "WAPE_pct"
    assert suivi.nom_valide("naïf (= dernière semaine)/h1/MAE") == "naïf_dernière semaine/h1/MAE"


def test_desactive_ne_fait_rien(monkeypatch):
    monkeypatch.setenv("DYNPROJECT_MLFLOW", "0")
    with suivi.execution("test", pharmacie="PH01", a=1) as s:
        assert not s.actif and s.id is None
        s.mesures({"x": 1.0})
        s.fichier("inexistant.csv")


def test_erreur_du_script_remontee(monkeypatch):
    monkeypatch.setenv("DYNPROJECT_MLFLOW", "0")
    with pytest.raises(ValueError), suivi.execution("test"):
        raise ValueError("calcul en échec")


@pytest.fixture
def mlflow_temporaire(monkeypatch, tmp_path):
    mlflow = pytest.importorskip("mlflow")
    monkeypatch.setenv("DYNPROJECT_MLFLOW", "1")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", (tmp_path / "mlruns").as_uri())
    return mlflow


def test_run_enregistre(mlflow_temporaire, tmp_path, monkeypatch):
    mlflow = mlflow_temporaire
    monkeypatch.setenv(suivi.VARIABLE_LOT, "lot123")
    f = tmp_path / "res.csv"
    f.write_text("a;b\n1;2\n", encoding="utf-8")
    with suivi.execution("test_suivi", pharmacie="PH03", simulations=100) as s:
        s.mesures({"WAPE_%": 12.5, "texte": "ignoré", "vide": None, "ok": True}, prefixe="modèle/")
        s.fichier(f, "sorties")
    run = mlflow.get_run(s.id)
    assert run.info.status == "FINISHED"
    assert run.data.params["simulations"] == "100" and run.data.params["pharmacie"] == "PH03"
    assert run.data.metrics["modèle/WAPE_pct"] == 12.5 and run.data.metrics["modèle/ok"] == 1
    assert "modèle/texte" not in run.data.metrics and "duree_s" in run.data.metrics
    assert run.data.tags["lot"] == "lot123" and run.data.tags["script"] == "test_suivi"
    assert [a.path for a in mlflow.MlflowClient().list_artifacts(s.id, "sorties")] == ["sorties/res.csv"]


def test_run_en_echec(mlflow_temporaire):
    with pytest.raises(SystemExit), suivi.execution("test_suivi") as s:
        raise SystemExit("arrêt")
    assert mlflow_temporaire.get_run(s.id).info.status == "FAILED"
