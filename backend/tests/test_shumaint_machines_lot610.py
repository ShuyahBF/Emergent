# Lot 610 — machines ShuMaint : rien n'est gardé tant que la machine n'est pas rattachée à un client.
import asyncio
import base64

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


def test_session_signee_gardee_seulement_rattachee_et_non_modifiee():
    """Lot 620 : l'archive d'une session n'est gardée que si la machine est rattachée et la signature exacte."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombres = cle.public_key().public_numbers()
    b64 = lambda o: base64.b64encode(o).decode()
    texte = "2026-12-25T01:00:00|DEBUT|ShuMaint\n2026-12-25T01:05:00|FIN|Fermeture é"
    envoi = {"empreinte": "b" * 64, "machine": "PC", "session": "20261225-010000-abc123", "texte": texte,
             "signature": b64(cle.sign(texte.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())),
             "module": b64(nombres.n.to_bytes(256, "big")), "exposant": b64(nombres.e.to_bytes(3, "big"))}
    db = AsyncMongoMockClient()["essai_s"]
    asyncio.new_event_loop().run_until_complete(db.users.insert_one({"id": "c1", "role": "client", "company": "Essai"}))
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_shumaint_machines_routes(db=db, api=api, get_current_user=lambda: {"role": "admin"})
    app.include_router(api)
    base = "/api/admin/shumaint-machines"
    with TestClient(app) as c:
        assert c.post("/api/shumaint/session", json=envoi).json() == {"associe": False}
        ident = c.get(base).json()["machines"][0]["id"]
        c.put(f"{base}/{ident}", json={"client_id": "c1"})
        assert c.post("/api/shumaint/session", json={**envoi, "texte": texte + "x"}).status_code == 422
        assert c.post("/api/shumaint/session", json=envoi).json() == {"associe": True}
        assert c.post("/api/shumaint/session", json=envoi).json() == {"associe": True}
        liste = c.get(f"{base}/{ident}/sessions").json()["sessions"]
        assert len(liste) == 1 and liste[0]["terminee"] and not liste[0]["cle_changee"] and liste[0]["lignes"] == 2
        assert c.get(f"{base}/{ident}/sessions/{envoi['session']}").json()["texte"] == texte
        assert "cle_session" not in c.get(base).json()["machines"][0]
