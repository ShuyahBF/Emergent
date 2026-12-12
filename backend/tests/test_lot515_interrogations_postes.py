"""Lot 515 — interrogations des postes Loois allégées (premier poste de charge du serveur).

1. Contrôle à distance : le « aucune demande » d'un poste est gardé en mémoire, et effacé dès qu'une demande est créée
   (le poste la voit à son interrogation suivante, jamais en retard).
2. Requêtes SQL à distance : la machine qui réclame une requête lit la file SANS les résultats ; les machines interdites
   sont gardées 5 s en mémoire, et une modification de la liste s'applique immédiatement.
MongoDB simulé. Lancer : cd backend && python -m pytest tests/test_lot515_interrogations_postes.py -q
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI, HTTPException, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.loois_sql_distant as sd  # noqa: E402
from routes.controle_distance import creer_routeur  # noqa: E402


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ------------------------------------------------------------------ 1. contrôle à distance
CLE_A = "LOOIS-A"
TECH = {"x-test-user": "tech"}
POSTE_A = {"x-loois-cle": CLE_A}


def _app_controle():
    base = mongomock_motor.AsyncMongoMockClient()["test_lot515_cd"]
    _run(base.support_loois_postes.insert_one({"id": "p1", "nom": "Pharmacie A — Caisse 1", "cle_client_code": "A"}))

    async def courant(request: Request):
        if request.headers.get("x-test-user") != "tech":
            raise HTTPException(status_code=401, detail="non connecté")
        return {"id": "tech", "email": "admin@sawalismartsystems.com", "full_name": "Technicien SAWALI"}

    async def identifier(db, cle, **_):
        return {CLE_A: {"type": "client", "code": "A"}}.get(cle)

    api = APIRouter(prefix="/api")
    api.include_router(creer_routeur(db=base, get_current_user=courant, identifier_cle=identifier, decode_token=lambda t: {}))
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), base


def _demande(client):
    return client.get("/api/controle-distance/poste/demande?poste_id=p1", headers=POSTE_A).json()["demande"]


def test_aucune_demande_gardee_en_memoire():
    client, base = _app_controle()
    assert _demande(client) is None
    # Une demande écrite EN DOUCE dans la base (sans passer par le serveur) n'est pas relue tout de suite : preuve que le
    # « rien » vient de la mémoire et que la base n'est plus interrogée à chaque appel
    _run(base.controle_distance_sessions.insert_one({"id": "x", "poste_id": "p1", "statut": "demandee", "cle_client_code": "A",
                                                    "cree_le": "2099-01-01T00:00:00+00:00", "expire_le": "2099-01-01T00:05:00+00:00"}))
    assert _demande(client) is None


def test_une_demande_creee_est_vue_a_l_interrogation_suivante():
    client, _ = _app_controle()
    assert _demande(client) is None                    # « rien » mis en mémoire
    r = client.post("/api/controle-distance/sessions", json={"poste_id": "p1", "mode": "controler"}, headers=TECH)
    assert r.status_code == 200, r.text
    d = _demande(client)                               # la création a effacé la mémoire : vue immédiatement
    assert d and d["session_id"] == r.json()["session_id"] and d["technicien"] == "Technicien SAWALI"


def test_refus_puis_nouvelle_demande():
    client, _ = _app_controle()
    sid = client.post("/api/controle-distance/sessions", json={"poste_id": "p1"}, headers=TECH).json()["session_id"]
    assert _demande(client)["session_id"] == sid
    client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": False}, headers=POSTE_A)
    assert _demande(client) is None                    # refusée : plus de demande (et « rien » en mémoire)
    sid2 = client.post("/api/controle-distance/sessions", json={"poste_id": "p1"}, headers=TECH).json()["session_id"]
    assert _demande(client)["session_id"] == sid2      # la nouvelle demande arrive sans attendre


# ------------------------------------------------------------------ 2. requêtes SQL à distance
CLE_SQL = "cle-sql-proprietaire-123"
OWNER = {"X-Loois-Sql-Cle": CLE_SQL}
CLES = {"LK-ipm-1": {"type": "client", "id": "k1", "code": "IPM"}, "LK-ipm-2": {"type": "client", "id": "k2", "code": "IPM"}}


def _poste(cle, machine):
    return {"X-Loois-Cle": cle, "X-Loois-Poste": machine, "X-Loois-Base": "IPM"}


@pytest.fixture()
def env_sql(monkeypatch):
    monkeypatch.setenv("LOOIS_SQL_DISTANT_CLE", CLE_SQL)
    db = mongomock_motor.AsyncMongoMockClient()["test_lot515_sql"]

    async def identifier(_db, cle):
        return CLES.get(cle or "")

    api = APIRouter(prefix="/api")
    sd.setup_loois_sql_distant_routes(db=db, api=api, identifier_cle=identifier)
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), db


def _deposer(client, sql="SELECT NumFacture FROM VenteClinique WHERE 1 = 1"):
    return client.post("/api/loois-sql/requetes", headers=OWNER, json={"client": "IPM", "sql": sql}).json()["id"]


def test_requete_remise_malgre_des_resultats_anciens_dans_la_file(env_sql):
    client, _ = env_sql
    # une première requête terminée AVEC des résultats reste dans la file
    r1 = _deposer(client)
    client.get("/api/loois-sql/poste/prochaine", headers=_poste("LK-ipm-1", "PC-1"))
    client.post("/api/loois-sql/poste/resultat", headers=_poste("LK-ipm-1", "PC-1"),
                json={"id": r1, "ok": True, "message": "2 ligne(s)", "colonnes": ["NumFacture"], "lignes": [["F001"], ["F002"]]})
    # une seconde requête est remise normalement (texte SQL complet), et les résultats de la première restent intacts
    r2 = _deposer(client, "SELECT Montant FROM VenteClinique WHERE NumFacture = 'F003'")
    a = client.get("/api/loois-sql/poste/prochaine", headers=_poste("LK-ipm-2", "PC-2"))
    assert a.status_code == 200 and a.json() == {"id": r2, "sql": "SELECT Montant FROM VenteClinique WHERE NumFacture = 'F003'"}
    d1 = client.get(f"/api/loois-sql/requetes/{r1}", headers=OWNER).json()
    assert d1["lignes"] == [["F001"], ["F002"]] and d1["colonnes"] == ["NumFacture"]


def test_machine_interdite_appliquee_immediatement(env_sql):
    client, _ = env_sql
    _deposer(client)
    # première lecture : liste vide gardée en mémoire 5 s
    assert client.get("/api/loois-sql/machines-interdites", headers=OWNER).json()["clients"] == {}
    # l'interdiction s'applique tout de suite (mémoire effacée à la modification)
    assert client.put("/api/loois-sql/machines-interdites/IPM", headers=OWNER, json={"machines": ["PC-1"]}).status_code == 200
    assert client.get("/api/loois-sql/poste/prochaine", headers=_poste("LK-ipm-1", "PC-1")).status_code == 204
    assert client.get("/api/loois-sql/poste/prochaine", headers=_poste("LK-ipm-2", "PC-2")).status_code == 200
    # et la levée de l'interdiction aussi
    rid = _deposer(client)
    client.put("/api/loois-sql/machines-interdites/IPM", headers=OWNER, json={"machines": []})
    b = client.get("/api/loois-sql/poste/prochaine", headers=_poste("LK-ipm-1", "PC-1"))
    assert b.status_code == 200 and b.json()["id"] == rid
