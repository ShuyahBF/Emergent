"""Lot 624 — temps de démarrage : texte nettoyé, IA réservée à Pro et Entreprise. MongoDB simulé, aucune IA réelle."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")
from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import shumaint_licences as SL  # noqa: E402
import routes.shumaint_licences as R  # noqa: E402

MESURES = {"demarrages": [{"le": "26/12 08:00", "total": 95000, "bureau": 60000, "apres": 35000}],
           "processus": [{"nom": r"C:\Users\awa\AppData\outil.exe", "debut": 20000, "cpu": 4000, "lu": 120}], "disque": "HDD", "memoire": 8}


def test_texte_sans_chemin():
    t = SL.texte_demarrage(MESURES)
    assert "outil.exe" in t and "awa" not in t and "total 95 s" in t
    assert SL.texte_demarrage({}) == ""


@pytest.mark.parametrize("formule,code", [("basic", 403), ("pro", 200), ("entreprise", 200)])
def test_ia_reservee_aux_formules_payantes(monkeypatch, formule, code):
    monkeypatch.setenv("JWT_SECRET", "secret-de-test")
    db = mongomock_motor.AsyncMongoMockClient()["test"]

    async def ia(texte):
        return "VERDICT : lent."

    api = APIRouter(prefix="/api")
    R.setup_shumaint_licences_routes(db=db, api=api, get_current_user=lambda: {"id": "a", "role": "admin"}, analyser_demarrage=ia,
                                     horloge=lambda: datetime(2026, 12, 26, tzinfo=timezone.utc))
    app = FastAPI()
    app.include_router(api)
    c = TestClient(app)
    lic = c.post("/api/admin/shumaint-licences", json={"client": "X", "formule": formule, "mode": "poste"}).json()
    p = c.post("/api/shumaint/activer", json={"code": lic["code"], "empreinte_poste": "a" * 64}).json()
    r = c.post("/api/shumaint/analyse-demarrage", json={"preuve": p["preuve"], "signature": p["signature"], "empreinte_poste": "a" * 64, "mesures": MESURES})
    assert r.status_code == code, r.text
