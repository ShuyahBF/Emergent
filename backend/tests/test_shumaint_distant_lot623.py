"""Lot 623 — parc distant de ShuMaint : clés de poste, ordres signés, liste fermée, infogérance, limites. MongoDB simulé."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")
from fastapi import APIRouter, FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import shumaint_distant as SD  # noqa: E402
import shumaint_licences as SL  # noqa: E402
import routes.shumaint_distant as RD  # noqa: E402
import routes.shumaint_licences as RL  # noqa: E402

ADMIN, POSTE = "a" * 64, "b" * 64


@pytest.fixture()
def monde(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "secret-de-test")
    db = mongomock_motor.AsyncMongoMockClient()["test"]
    horloge = lambda: datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc)

    async def utilisateur(request: Request):
        return {"id": "admin", "role": request.headers.get("X-Role", "admin"), "email": "admin@sawali"}

    api = APIRouter(prefix="/api")
    RL.setup_shumaint_licences_routes(db=db, api=api, get_current_user=utilisateur, horloge=horloge)
    RD.setup_shumaint_distant_routes(db=db, api=api, get_current_user=utilisateur, horloge=horloge)
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), db


def console(c, **champs):
    base = {"client": "Clinique Test", "formule": "pro", "mode": "poste", "parc": "multisites", "machines_max": 1, **champs}
    r = c.post("/api/admin/shumaint-licences", json=base)
    assert r.status_code == 200, r.text
    preuve = c.post("/api/shumaint/activer", json={"code": r.json()["code"], "empreinte_poste": ADMIN}).json()
    return r.json()["licence"]["id"], {"preuve": preuve["preuve"], "signature": preuve["signature"], "empreinte_poste": ADMIN}


def test_liste_fermee_et_formules():
    assert not SD.action_permise("formater", "entreprise") and not SD.action_permise("effacer", "entreprise")
    assert SD.action_permise("optimiser", "pro") and not SD.action_permise("image", "pro") and SD.action_permise("image", "entreprise")
    assert not SD.action_permise("sante", "basic")


def test_parc_reserve_a_pro_et_entreprise(monde):
    c, _ = monde
    r = c.post("/api/admin/shumaint-licences", json={"client": "X", "formule": "basic", "mode": "poste", "parc": "reseau", "machines_max": 3})
    assert r.status_code == 422


def test_poste_ordre_signe_resultat_et_infogerance(monde):
    c, db = monde
    licence, preuve = console(c)
    r = c.post("/api/shumaint/console/poste", json={**preuve, "operation": "ajouter", "nom": "Accueil", "site": "Bobo"}).json()
    cle, poste = r["cle"], r["postes"][0]["id"]
    assert r["postes"][0]["site"] == "Bobo" and cle not in str(r["postes"])
    assert c.post("/api/shumaint/console/poste", json={**preuve, "operation": "ajouter", "nom": "Caisse"}).status_code == 409   # limite

    # Depuis le lot 625 l'infogérance est autorisée par défaut ; le client la retire : SAWALI ne peut plus agir
    c.post("/api/shumaint/console/infogerance", json={**preuve, "autoriser": False})
    assert c.post(f"/api/admin/shumaint-distant/{licence}/ordre", json={"poste_id": poste, "action": "sante"}).status_code == 403
    assert c.post("/api/shumaint/console/ordre", json={**preuve, "poste_id": poste, "action": "image"}).status_code == 403     # Pro
    assert c.post("/api/shumaint/console/ordre", json={**preuve, "poste_id": poste, "action": "optimiser"}).status_code == 200

    signal = {"cle": cle, "empreinte": POSTE, "machine": "PC-ACCUEIL", "tableau": {"alertes": ["Disque faible"], "recommandations": [{"action": "sante", "raison": "x"}, {"action": "formater"}]}}
    ordres = c.post("/api/shumaint/distant/signal", json=signal).json()["ordres"]
    assert len(ordres) == 1 and "action=optimiser" in ordres[0]["texte"]
    public = db.shumaint_reglages
    assert public is not None
    ident = ordres[0]["texte"].split("\n")[0].split("=")[1]
    assert c.post("/api/shumaint/distant/signal", json=signal).json()["ordres"] == []                                    # remis une fois
    assert c.post("/api/shumaint/distant/resultat", json={"cle": cle, "empreinte": POSTE, "ordre": ident, "reussi": True, "resultat": "Terminé"}).json()["ok"]
    vue = c.post("/api/shumaint/console/postes", json=preuve).json()
    assert [x["action"] for x in vue["postes"][0]["tableau"]["recommandations"]] == ["sante"]
    assert c.post("/api/shumaint/console/ordres", json={**preuve, "poste_id": poste}).json()["ordres"][0]["statut"] == "fait"

    # Autre ordinateur avec la même clé : refusé ; clé régénérée : l'ancienne ne marche plus
    assert c.post("/api/shumaint/distant/signal", json={"cle": cle, "empreinte": "c" * 64}).status_code == 409
    nouvelle = c.post("/api/shumaint/console/poste", json={**preuve, "operation": "regenerer", "poste_id": poste}).json()["cle"]
    assert c.post("/api/shumaint/distant/signal", json=signal).status_code == 404
    assert c.post("/api/shumaint/distant/signal", json={**signal, "cle": nouvelle}).status_code == 200

    assert c.post("/api/shumaint/console/infogerance", json={**preuve, "autoriser": True}).json()["infogerance"]
    assert c.post(f"/api/admin/shumaint-distant/{licence}/ordre", json={"poste_id": poste, "action": "sante"}).status_code == 200
    assert c.get(f"/api/admin/shumaint-distant/{licence}", headers={"X-Role": "client"}).status_code == 403
    c.post("/api/shumaint/console/infogerance", json={**preuve, "autoriser": False})
    assert c.post("/api/shumaint/distant/signal", json={**signal, "cle": nouvelle}).json()["ordres"] == []               # ordre SAWALI annulé


def test_preuve_falsifiee_refusee(monde):
    c, _ = monde
    _, preuve = console(c)
    faux = {**preuve, "preuve": preuve["preuve"].replace("formule=pro", "formule=entreprise")}
    assert c.post("/api/shumaint/console/postes", json=faux).status_code == 401
