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


def test_rapport_garde_pour_toute_machine_et_historique():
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
    # Lot 640 : gardé même sans client connu, et visible dans l'historique de la machine
    assert c.post("/api/shumaint/rapport", json=corps).json() == {"associe": False}
    machine = c.get("/api/admin/shumaint-machines").json()["machines"][0]
    assert machine["documents"] == 1
    plan = {**corps, "numero": "R-CLINIQUE-PC1-001122334455-20261226-110000", "type": "Plan Du Réseau", "format": "png"}
    assert c.post("/api/shumaint/rapport", json=plan).status_code == 200
    histoire = c.get(f"/api/admin/shumaint-machines/{machine['id']}/documents").json()["documents"]
    assert sorted(d["type"] for d in histoire) == ["Démarrage", "Plan Du Réseau"] and all("contenu" not in d for d in histoire)

    async def rattacher():
        await db.users.insert_one({"id": "cli", "role": "client", "company": "Clinique Test"})
        await db.shumaint_machines.update_one({"id": machine["id"]}, {"$set": {"client_id": "cli"}})

    import asyncio
    asyncio.run(rattacher())
    assert c.post("/api/shumaint/machine", json={"empreinte": "a" * 64}).json()["client"] == "Clinique Test"
    for _ in range(2):                                              # même numéro : remplacé, pas doublé
        assert c.post("/api/shumaint/rapport", json=corps).json() == {"associe": True}
    liste = c.get("/api/admin/shumaint-rapports").json()["rapports"]
    assert len(liste) == 2 and "contenu" not in liste[0]
    liste = [r for r in liste if r["type"] == "Démarrage"]
    assert len(liste) == 1 and liste[0]["client"] == "Clinique Test"
    assert c.get(f"/api/admin/shumaint-rapports/{liste[0]['id']}").json()["contenu"] == corps["contenu"]
    assert c.post("/api/shumaint/rapport", json={**corps, "numero": "../x"}).status_code == 422


def test_plan_nettoye():
    p = SD.nettoyer_plan({"noeuds": [{"id": "n1", "type": "box", "nom": "Box", "x": 10, "y": 20}, {"id": "n2", "type": "virus"}, {"id": "n3", "type": "poste", "x": 99999}],
                          "liens": [["n1", "n3"], ["n1", "absent"], ["n1", "n1"]]})
    assert [n["id"] for n in p["noeuds"]] == ["n1", "n3"] and p["noeuds"][1]["x"] == 0 and p["liens"] == [["n1", "n3"]]


def test_plan_diagramme_garde_styles_et_formes():
    """Lot 637 : formes, taille, couleurs, IP et apparence des lignes conservées ; valeurs inconnues écartées."""
    p = SD.nettoyer_plan({"noeuds": [{"id": "n1", "type": "cadre", "nom": "Salle", "l": 400, "h": 300, "fond": "#00FF00", "couleur": "rouge"},
                                     {"id": "n2", "type": "poste", "ip": "192.168.1.20"}, {"id": "n3", "type": "resistance", "ip": "999.1.1.1"}],
                          "liens": [["n2", "n3"]],
                          "styles": [{"de": "n2", "a": "n3", "couleur": "#FF0000", "epaisseur": 5, "fin": "fleche", "forme": "coude", "trait": "zigzag", "texte": "Fibre"},
                                     {"de": "n1", "a": "n2", "epaisseur": 3}]})
    assert p["noeuds"][0]["l"] == 400 and p["noeuds"][0]["fond"] == "#00FF00" and "couleur" not in p["noeuds"][0]
    assert p["noeuds"][1]["ip"] == "192.168.1.20" and "ip" not in p["noeuds"][2]
    assert p["styles"] == [{"de": "n2", "a": "n3", "fin": "fleche", "forme": "coude", "couleur": "#FF0000", "epaisseur": 5, "texte": "Fibre"}]


def test_plan_points_de_passage_bornes():
    """Lot 638 : points de passage gardés (8 au plus), valeurs hors bornes écartées."""
    p = SD.nettoyer_plan({"noeuds": [{"id": "n1", "type": "box"}, {"id": "n2", "type": "poste"}], "liens": [["n1", "n2"]],
                          "styles": [{"de": "n1", "a": "n2", "points": [[10, 20], [9999, 1], "x", [30, 40]] + [[1, 1]] * 20}]})
    assert p["styles"][0]["points"][:2] == [[10, 20], [30, 40]] and len(p["styles"][0]["points"]) <= 8


def test_plan_dessins_importes():
    """Lot 639 : seuls les PNG utilisés sont gardés ; un dessin sans image valable est écarté."""
    png = "iVBORw0KGgoAAAANSUhEUg=="
    p = SD.nettoyer_plan({"noeuds": [{"id": "n1", "type": "dessin", "image": "d1"}, {"id": "n2", "type": "dessin", "image": "d2"},
                                     {"id": "n3", "type": "camera"}],
                          "images": {"d1": png, "d2": "PHNjcmlwdD4=", "d3": png, "x": png}})
    assert [n["id"] for n in p["noeuds"]] == ["n1", "n3"] and p["images"] == {"d1": png}
    assert "images" not in SD.nettoyer_plan({"noeuds": []})
