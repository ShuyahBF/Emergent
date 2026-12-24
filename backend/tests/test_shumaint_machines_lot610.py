# Lot 610 — machines ShuMaint : rien n'est gardé tant que la machine n'est pas rattachée à un client.
import asyncio

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from routes.shumaint_machines import nettoyer_mesure, setup_shumaint_machines_routes


def test_mesures_gardees_seulement_pour_une_machine_rattachee():
    db = AsyncMongoMockClient()["essai"]
    asyncio.new_event_loop().run_until_complete(db.users.insert_one({"id": "c1", "role": "client", "company": "Clinique Essai"}))
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"role": "admin", "email": "a@b.c"}
    setup_shumaint_machines_routes(db=db, api=api, get_current_user=lambda: utilisateur)
    app.include_router(api)
    poste = {"empreinte": "a" * 64, "machine": "PC-ESSAI", "systeme": "Windows 10", "version": "1.16.0"}
    batterie = {**poste, "categorie": "batterie", "donnees": {"niveau": 64, "sante": 71, "autonomie_min": 180.5,
                "paliers": [{"t": "2026-12-24T10:00:00", "de": 66, "a": 65, "min": 3.1}, {"de": 1, "a": 5, "min": 2}]}}
    base = "/api/admin/shumaint-machines"
    with TestClient(app) as c:
        assert c.post("/api/shumaint/machine", json=poste).json() == {"associe": False}
        assert c.post("/api/shumaint/mesures", json=batterie).json() == {"associe": False}
        liste = c.get(base).json()
        m = liste["machines"][0]
        assert m["mesures"] == 0 and "empreinte" not in m and liste["clients"] == [{"id": "c1", "nom": "Clinique Essai"}]
        assert c.put(f"{base}/{m['id']}", json={"client_id": "inconnu"}).status_code == 422
        assert c.put(f"{base}/{m['id']}", json={"client_id": "c1"}).status_code == 200
        assert c.post("/api/shumaint/mesures", json=batterie).json() == {"associe": True}
        lignes = c.get(f"{base}/{m['id']}/mesures").json()["mesures"]
        assert lignes[0]["donnees"]["niveau"] == 64 and len(lignes[0]["donnees"]["paliers"]) == 1
        assert c.post("/api/shumaint/mesures", json={**batterie, "categorie": "autre"}).status_code == 422
        assert c.post("/api/shumaint/machine", json={**poste, "empreinte": "z" * 64}).status_code == 422
        utilisateur["role"] = "client"
        assert c.get(base).status_code == 403
        utilisateur["role"] = "admin"
        assert c.delete(f"{base}/{m['id']}").status_code == 200 and c.get(base).json()["machines"] == []


def test_mesures_absurdes_ecartees():
    assert nettoyer_mesure("batterie", {"niveau": 250}) is None and nettoyer_mesure("operation", {}) is None
    assert nettoyer_mesure("etat", {"disques": "x"}) is None
