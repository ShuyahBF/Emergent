"""Lot 507 — SQL distant : arrêt FORCÉ d'une requête qui ne répond pas, et TRACE des échanges avec Loois distant. MongoDB simulé.
Lancer : cd backend && python -m pytest tests/test_lot507_sql_distant_arret_trace.py -q"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, Depends, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.loois_sql_distant as sd  # noqa: E402

CLE = "cle-sql-proprietaire-123"
OWNER = {"X-Loois-Sql-Cle": CLE}
CLES_CLIENTS = {"LK-ipm-1": {"type": "client", "id": "k1", "code": "IPM"}}
UTILISATEUR = {"role": "admin", "email": "admin@test"}


def poste(cle="LK-ipm-1", machine="PC-CAISSE", base="IPM"):
    return {"X-Loois-Cle": cle, "X-Loois-Poste": machine, "X-Loois-Base": base}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("LOOIS_SQL_DISTANT_CLE", CLE)
    db = mongomock_motor.AsyncMongoMockClient()["test507"]

    async def identifier(_db, cle):
        return CLES_CLIENTS.get(cle or "")

    async def utilisateur():
        return UTILISATEUR

    api = APIRouter(prefix="/api")
    sd.setup_loois_sql_distant_routes(db=db, api=api, get_current_user=utilisateur, identifier_cle=identifier)
    app = FastAPI()
    app.include_router(api)
    UTILISATEUR["role"] = "admin"
    return TestClient(app), db


def deposer(c, sql="SELECT * FROM Krakatu"):
    return c.post("/api/admin/loois-sql/requetes", json={"client": "IPM", "sql": sql, "confirme_modification": True}).json()["id"]


def test_arret_force_d_une_requete_en_attente(env):
    c, _ = env
    rid = deposer(c)
    r = c.post(f"/api/admin/loois-sql/requetes/{rid}/arreter")
    assert r.status_code == 200 and r.json()["etat"] == "arretee" and "PAS été exécutée" in r.json()["message"]
    d = c.get(f"/api/admin/loois-sql/requetes/{rid}").json()
    assert d["etat"] == "arretee" and d["fin_le"] and d["ok"] is False
    # une machine qui réclame ensuite ne reçoit JAMAIS une requête arrêtée
    assert c.get("/api/loois-sql/poste/prochaine", headers=poste()).status_code == 204
    # déjà arrêtée : rien à arrêter ; inconnue : 404
    assert c.post(f"/api/admin/loois-sql/requetes/{rid}/arreter").status_code == 409
    assert c.post("/api/admin/loois-sql/requetes/inconnue/arreter").status_code == 404


def test_arret_force_d_une_requete_prise_puis_resultat_refuse(env):
    c, _ = env
    rid = deposer(c, "UPDATE VenteClinique SET Mag = 'X' WHERE Référence = 'R-1'")
    pris = c.get("/api/loois-sql/poste/prochaine", headers=poste())
    assert pris.status_code == 200 and pris.json()["id"] == rid
    r = c.post(f"/api/admin/loois-sql/requetes/{rid}/arreter")
    assert r.status_code == 200 and "PC-CAISSE" in r.json()["message"] and "vérifiez dans la base" in r.json()["message"]       # une modification déjà exécutée n'est pas annulée : on le dit
    # la machine répond quand même : son résultat est REFUSÉ, la requête reste « arrêtée »
    rep = c.post("/api/loois-sql/poste/resultat", headers=poste(), json={"id": rid, "ok": True, "lignes_affectees": 1})
    assert rep.status_code == 409
    assert c.get(f"/api/admin/loois-sql/requetes/{rid}").json()["etat"] == "arretee"


def test_une_requete_finie_ne_s_arrete_pas(env):
    c, _ = env
    rid = deposer(c)
    c.get("/api/loois-sql/poste/prochaine", headers=poste())
    assert c.post("/api/loois-sql/poste/resultat", headers=poste(), json={"id": rid, "ok": True, "colonnes": ["a"], "lignes": [["1"]]}).status_code == 200
    assert c.post(f"/api/admin/loois-sql/requetes/{rid}/arreter").status_code == 409
    assert c.get(f"/api/admin/loois-sql/requetes/{rid}").json()["etat"] == "terminee"          # le résultat reste intact


def test_arret_reserve_a_l_administrateur_ou_a_la_cle(env):
    c, _ = env
    rid = deposer(c)
    UTILISATEUR["role"] = "agent"
    assert c.post(f"/api/admin/loois-sql/requetes/{rid}/arreter").status_code == 403
    assert c.get("/api/admin/loois-sql/trace").status_code == 403
    UTILISATEUR["role"] = "admin"
    assert c.post(f"/api/loois-sql/requetes/{rid}/arreter").status_code == 401                 # sans la clé SQL à distance
    r = c.post(f"/api/loois-sql/requetes/{rid}/arreter", headers=OWNER)                        # Loois (clé) peut aussi arrêter
    assert r.status_code == 200 and "Loois" in r.json()["message"]


def test_trace_des_echanges_avec_loois_distant(env):
    c, db = env
    rid = deposer(c, "SELECT [Code] FROM [Utilisateur] WHERE [Mot_de_Passe] = 'secret-123'")
    c.get("/api/loois-sql/poste/prochaine", headers=poste())
    c.post("/api/loois-sql/poste/resultat", headers=poste(), json={"id": rid, "ok": True, "colonnes": ["Code"], "lignes": [["A"]], "duree_ms": 42})
    rid2 = deposer(c)
    c.post(f"/api/admin/loois-sql/requetes/{rid2}/arreter")
    c.post("/api/loois-sql/poste/resultat", headers=poste(), json={"id": rid2, "ok": True})      # résultat refusé
    t = c.get("/api/admin/loois-sql/trace").json()
    evts = [(l["requete"], l["evenement"]) for l in reversed(t["lignes"])]
    assert (rid, "deposee") in evts and (rid, "prise") in evts and (rid, "resultat") in evts
    assert (rid2, "deposee") in evts and (rid2, "arretee") in evts and (rid2, "resultat_refuse") in evts
    res = next(l for l in t["lignes"] if l["requete"] == rid and l["evenement"] == "resultat")
    assert res["machine"] == "PC-CAISSE" and res["client"] == "IPM" and "1 ligne" in res["detail"] and "42 ms" in res["detail"]
    assert "secret-123" not in str(t) and "Mot_de_Passe" not in str(t) and "FROM" not in str(t["lignes"])                      # JAMAIS le texte SQL ni un résultat dans la trace
    assert t["evenements"]["arretee"] == "Arrêt forcé"
    # filtre par client, ordre du plus récent au plus ancien
    assert c.get("/api/admin/loois-sql/trace", params={"client": "CMC"}).json()["lignes"] == []
    assert t["lignes"][0]["quand"] >= t["lignes"][-1]["quand"]
    # trace aussi lisible avec la clé de Loois
    assert c.get("/api/loois-sql/trace", headers=OWNER).status_code == 200 and c.get("/api/loois-sql/trace").status_code == 401


def test_trace_bornee_et_delais_traces(env):
    c, db = env
    import asyncio
    from datetime import datetime, timedelta, timezone
    rid = deposer(c)
    vieux = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    asyncio.new_event_loop().run_until_complete(db.loois_reglages.update_one({"id": "sql_distant", "requetes.id": rid}, {"$set": {"requetes.$.cree_le": vieux}}))
    assert c.get(f"/api/admin/loois-sql/requetes/{rid}").json()["etat"] == "expiree"             # vieillissement
    t = c.get("/api/admin/loois-sql/trace").json()
    assert any(l["requete"] == rid and l["evenement"] == "expiree" for l in t["lignes"])
    assert sd.peut_arreter("attente") and sd.peut_arreter("prise") and not sd.peut_arreter("terminee") and not sd.peut_arreter("arretee") and not sd.peut_arreter(None)
