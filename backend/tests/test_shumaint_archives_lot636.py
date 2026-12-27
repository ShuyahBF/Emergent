# Lot 636 — rapports ShuMaint : rangés sous la licence quelle que soit la formule, relus par les bons postes seulement.
import base64
from datetime import datetime, timezone

import shumaint_licences as SL
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from routes.shumaint_machines import setup_shumaint_machines_routes

A, B = "a" * 64, "b" * 64


def test_archive_par_licence(monkeypatch):
    # La preuve est remplacée par un texte simple : la vraie signature est testée au lot 589
    monkeypatch.setattr(SL, "lire_preuve", lambda t: dict(zip(("licence", "empreinte", "mode"), t.split("|") + ["poste"])) if t else None)
    monkeypatch.setattr(SL, "lire_cle", lambda t: "cle")
    monkeypatch.setattr(SL, "signature_valide", lambda p, s, c: s == "ok")
    monkeypatch.setattr(SL, "etat_licence", lambda lic, jour: "active")
    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_shumaint_machines_routes(db=db, api=api, get_current_user=lambda: {"role": "admin"}, horloge=lambda: datetime(2026, 12, 27, tzinfo=timezone.utc))
    app.include_router(api)
    c = TestClient(app)
    import asyncio
    asyncio.run(db.shumaint_licences.insert_many([
        {"id": "L1", "formule": "basic", "client": "Boutique", "activations": [{"empreinte": A}, {"empreinte": B}]}]))

    def envoyer(empreinte, fmt, signature="ok"):
        return c.post("/api/shumaint/rapport", json={"empreinte": empreinte, "machine": "PC-" + empreinte[0], "numero": "R-TEST-000001", "type": "Temps De Démarrage",
                                                     "format": fmt, "contenu": base64.b64encode(b"x").decode(), "preuve": "L1|" + empreinte, "signature": signature}).json()

    assert envoyer(A, "html", "faux") == {"associe": False}           # preuve refusée et poste sans client : rien n'est gardé
    assert envoyer(A, "html") == {"associe": True}
    assert envoyer(A, "pdf") == {"associe": True}                     # même numéro, autre format : les deux restent
    assert envoyer(B, "html") == {"associe": True}

    def demande(empreinte, **plus):
        return {"preuve": "L1|" + empreinte, "signature": "ok", "empreinte_poste": empreinte, **plus}

    liste = c.post("/api/shumaint/rapports/liste", json=demande(A)).json()["rapports"]
    assert sorted(r["format"] for r in liste) == ["html", "pdf"] and {r["machine"] for r in liste} == {"PC-a"}
    assert c.post("/api/shumaint/rapports/lire", json=demande(B, id=liste[0]["id"])).status_code == 404     # Basic : pas les rapports d'un autre poste
    assert c.post("/api/shumaint/rapports/liste", json={**demande(A), "signature": "faux"}).status_code == 401
    asyncio.run(db.shumaint_licences.update_one({"id": "L1"}, {"$set": {"formule": "entreprise"}}))
    assert len(c.post("/api/shumaint/rapports/liste", json=demande(B)).json()["rapports"]) == 3
    assert c.post("/api/shumaint/rapports/lire", json=demande(B, id=liste[0]["id"])).json()["contenu"]
