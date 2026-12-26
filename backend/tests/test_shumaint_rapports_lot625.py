"""Lot 625 — rapports des postes et plan du réseau. MongoDB simulé."""
import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")
from fastapi import APIRouter, FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import shumaint_distant as SD  # noqa: E402
import routes.shumaint_machines as R  # noqa: E402


def test_rapport_garde_seulement_pour_un_client_connu():
    db = mongomock_motor.AsyncMongoMockClient()["test"]

    async def utilisateur(request: Request):
        return {"id": "a", "role": "admin"}

    api = APIRouter(prefix="/api")
    R.setup_shumaint_machines_routes(db=db, api=api, get_current_user=utilisateur)
    app = FastAPI()
    app.include_router(api)
    c = TestClient(app)
    corps = {"empreinte": "a" * 64, "machine": "PC1", "numero": "R-CLINIQUE-PC1-001122334455-20261226-100000", "type": "Démarrage",
             "format": "html", "contenu": base64.b64encode(b"<html></html>").decode()}
    assert c.post("/api/shumaint/rapport", json=corps).json() == {"associe": False}
    machine = c.get("/api/admin/shumaint-machines").json()["machines"][0]

    async def rattacher():
        await db.users.insert_one({"id": "cli", "role": "client", "company": "Clinique Test"})
        await db.shumaint_machines.update_one({"id": machine["id"]}, {"$set": {"client_id": "cli"}})

    import asyncio
    asyncio.run(rattacher())
    assert c.post("/api/shumaint/machine", json={"empreinte": "a" * 64}).json()["client"] == "Clinique Test"
    for _ in range(2):                                              # même numéro : remplacé, pas doublé
        assert c.post("/api/shumaint/rapport", json=corps).json() == {"associe": True}
    liste = c.get("/api/admin/shumaint-rapports").json()["rapports"]
    assert len(liste) == 1 and "contenu" not in liste[0] and liste[0]["client"] == "Clinique Test"
    assert c.get(f"/api/admin/shumaint-rapports/{liste[0]['id']}").json()["contenu"] == corps["contenu"]
    assert c.post("/api/shumaint/rapport", json={**corps, "numero": "../x"}).status_code == 422


def test_plan_nettoye():
    p = SD.nettoyer_plan({"noeuds": [{"id": "n1", "type": "box", "nom": "Box", "x": 10, "y": 20}, {"id": "n2", "type": "virus"}, {"id": "n3", "type": "poste", "x": 99999}],
                          "liens": [["n1", "n3"], ["n1", "absent"], ["n1", "n1"]]})
    assert [n["id"] for n in p["noeuds"]] == ["n1", "n3"] and p["noeuds"][1]["x"] == 0 and p["liens"] == [["n1", "n3"]]
