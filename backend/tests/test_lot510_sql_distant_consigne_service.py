"""Lot 510 — SQL distant : l'administrateur DÉSIGNE la base d'un service Loois installé sans /docx=, /doc= ni /ekol ; le service la réclame (clé client) puis confirme. MongoDB simulé."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.loois_sql_distant as sd  # noqa: E402

CLES = {"LK-scf-1": {"type": "client", "id": "k1", "code": "SCF"}, "LK-commune": {"type": "commune"}}
UTILISATEUR = {"role": "admin", "email": "admin@test"}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("LOOIS_SQL_DISTANT_CLE", "cle-sql-proprietaire-123")
    db = mongomock_motor.AsyncMongoMockClient()["test510"]

    async def identifier(_db, cle):
        return CLES.get(cle or "")

    async def utilisateur():
        return UTILISATEUR

    api = APIRouter(prefix="/api")
    sd.setup_loois_sql_distant_routes(db=db, api=api, get_current_user=utilisateur, identifier_cle=identifier)
    app = FastAPI()
    app.include_router(api)
    UTILISATEUR["role"] = "admin"
    return TestClient(app), db


def entetes(cle="LK-scf-1", machine="XRVEUR"):
    return {"X-Loois-Cle": cle, "X-Loois-Poste": machine}


def test_argument_fabrique_jamais_de_texte_libre():
    assert sd.argument_consigne("biolog", "scf") == "/docx=SCF"
    assert sd.argument_consigne("Aizenta", "SCF") == "/doc=SCF"
    assert sd.argument_consigne("ekol", "") == "/ekol"
    for mauvais in (("biolog", "SCF & del *"), ("biolog", ""), ("biolog", "A" * 21), ("autre", "SCF"), ("", "SCF"), ("aizenta", "S C")):
        assert sd.argument_consigne(*mauvais) is None


def test_consigne_de_bout_en_bout(env):
    c, _ = env
    # rien de désigné : le service reçoit « rien à faire »
    assert c.get("/api/loois-sql/poste/consigne", headers=entetes()).status_code == 204
    r = c.put("/api/admin/loois-sql/consigne-service", json={"machine": "xrveur", "application": "aizenta", "code": "scf"})
    assert r.status_code == 200 and r.json()["argument"] == "/doc=SCF"
    # la machine (nom sans tenir compte de la casse) la reçoit
    g = c.get("/api/loois-sql/poste/consigne", headers=entetes(machine="XRVEUR"))
    assert g.status_code == 200 and g.json() == {"argument": "/doc=SCF"}
    # une autre machine ne la reçoit pas
    assert c.get("/api/loois-sql/poste/consigne", headers=entetes(machine="AUTRE")).status_code == 204
    # confirmation, puis visible dans le diagnostic et la trace
    assert c.post("/api/loois-sql/poste/consigne/appliquee", headers=entetes()).status_code == 200
    d = c.get("/api/admin/loois-sql/trace", params={"client": "SCF"}).json()
    evts = [x["evenement"] for x in d["lignes"]]
    assert "consigne" in evts and "consigne_appliquee" in evts
    # retrait
    assert c.put("/api/admin/loois-sql/consigne-service", json={"machine": "XRVEUR", "application": ""}).json()["argument"] is None
    assert c.get("/api/loois-sql/poste/consigne", headers=entetes()).status_code == 204


def test_droits_et_validation(env):
    c, _ = env
    assert c.put("/api/admin/loois-sql/consigne-service", json={"machine": "X", "application": "biolog", "code": "A;B"}).status_code == 422
    assert c.put("/api/admin/loois-sql/consigne-service", json={"application": "biolog", "code": "SCF"}).status_code == 422
    # le service doit présenter une clé CLIENT (la clé commune et l'absence de clé sont refusées)
    assert c.get("/api/loois-sql/poste/consigne", headers=entetes(cle="LK-commune")).status_code == 401
    assert c.get("/api/loois-sql/poste/consigne").status_code == 401
    UTILISATEUR["role"] = "lecteur"
    assert c.put("/api/admin/loois-sql/consigne-service", json={"machine": "X", "application": "biolog", "code": "SCF"}).status_code == 403
