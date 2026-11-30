"""Lot 508 — SQL distant : DIAGNOSTIC « où ça bloque côté Loois distant ? » (service à l'écoute ? réponses bloquées ? HFSQL a-t-il exécuté ?). MongoDB simulé."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.loois_sql_distant as sd  # noqa: E402

MAINT = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


def il_y_a(s):
    return (MAINT - timedelta(seconds=s)).isoformat()


def pres(machine="PC-SCF", age=60, version="1.2.3"):
    return {"site": "SCF", "machine": machine, "vu_le": il_y_a(age), "version": version, "application": "LooisSyncService"}


def diag(presences=(), ages=None, interdites=(), favorites=(), derniere=None, traces=(), autres=None):
    return sd.diagnostiquer("SCF", list(presences), ages or {}, list(interdites), list(favorites), derniere, list(traces), MAINT, autres)


def q(d, cle):
    return next(x for x in d["questions"] if x["cle"] == cle)


def test_service_a_l_ecoute():
    d = diag([pres()], {"PC-SCF": 3.0})
    assert q(d, "service")["etat"] == "ok" and "PC-SCF" in q(d, "service")["texte"] and "il y a 3 s" in q(d, "service")["texte"]
    assert d["machines"][0]["ecoute"] is True and d["machines"][0]["presente"] is True


def test_service_allume_mais_n_interroge_plus_la_file():
    # le cas de la capture : « SCF en ligne » (signal de présence) mais plus aucun appel à la file
    d = diag([pres(age=120)], {})
    t = q(d, "service")
    assert t["etat"] == "erreur" and "ALLUMÉ" in t["texte"] and "n'INTERROGE PLUS" in t["texte"] and "version 1.2.3" in t["texte"] and "maj.ps1" in t["texte"]


def test_service_ou_machine_arretes_ou_inconnus():
    d = diag([pres(age=3 * 3600)], {})
    assert q(d, "service")["etat"] == "erreur" and "Aucun signal récent" in q(d, "service")["texte"] and "il y a 3 h" in q(d, "service")["texte"]
    d = diag([], {})
    assert "jamais signalé" in q(d, "service")["texte"] and "SCF" in q(d, "service")["texte"]


def test_toutes_les_machines_interdites():
    d = diag([pres()], {"PC-SCF": 2.0}, interdites=["pc-scf"])
    assert q(d, "service")["etat"] == "erreur" and "INTERDITES" in q(d, "service")["texte"]
    assert d["machines"][0]["interdite"] is True


def test_machine_qui_interroge_sous_un_autre_code_de_base():
    d = diag([pres(age=100)], {}, autres={"myAurora-SCF": ["PC-SCF"]})
    assert q(d, "service")["etat"] == "erreur" and "sous le code « myAurora-SCF »" in q(d, "service")["texte"] and "mauvais code de base" in q(d, "service")["texte"]


def req(**kw):
    base = {"id": "abc", "etat": "attente", "machine": None, "cree_le": il_y_a(100), "prise_le": None, "fin_le": None, "ok": None, "message": "", "base": "", "duree_ms": 0, "lignes_affectees": 0}
    base.update(kw)
    return base


def test_requete_pas_prise_rien_ne_peut_repondre():
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req())
    assert q(d, "reponses")["etat"] == "inconnu" and "PAS encore été prise" in q(d, "reponses")["texte"]
    assert "jamais arrivée jusqu'à HFSQL" in q(d, "hfsql")["texte"]


def test_requete_prise_sans_reponse_reponse_bloquee():
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="prise", machine="PC-SCF", prise_le=il_y_a(180)))
    assert q(d, "reponses")["etat"] == "erreur" and "RIEN renvoyé" in q(d, "reponses")["texte"] and "bloquée" in q(d, "reponses")["texte"]
    assert q(d, "hfsql")["etat"] == "inconnu"
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="prise", machine="PC-SCF", prise_le=il_y_a(10)))
    assert q(d, "reponses")["etat"] == "ok" and "exécution en cours" in q(d, "reponses")["texte"]          # 10 s : pas encore anormal


def test_hfsql_a_execute_ou_renvoye_une_erreur():
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="terminee", machine="PC-SCF", prise_le=il_y_a(30), ok=True, base="myAurora-SCF", duree_ms=412, lignes_affectees=3))
    assert q(d, "reponses")["etat"] == "ok" and "412 ms" in q(d, "reponses")["texte"]
    assert q(d, "hfsql")["etat"] == "ok" and "myAurora-SCF" in q(d, "hfsql")["texte"] and "3 ligne" in q(d, "hfsql")["texte"]
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="echec", machine="PC-SCF", prise_le=il_y_a(30), ok=False, message="Erreur 70114 : fichier non décrit"))
    assert q(d, "reponses")["etat"] == "ok" and q(d, "hfsql")["etat"] == "erreur" and "70114" in q(d, "hfsql")["texte"]


def test_sans_reponse_arretee_expiree():
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="sans_reponse", machine="PC-SCF", prise_le=il_y_a(900)))
    assert q(d, "reponses")["etat"] == "erreur" and "BLOQUÉE" in q(d, "reponses")["texte"] and "vérifiez dans la base" in q(d, "hfsql")["texte"].lower()
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="arretee", message="Arrêt forcé par admin"))
    assert "arrêtée de force" in q(d, "reponses")["texte"]
    d = diag([pres()], {}, derniere=req(etat="expiree"))
    assert "expiré" in q(d, "reponses")["texte"]


def test_reponse_refusee_par_sawali_signalee():
    trace = [{"evenement": "resultat_refuse", "machine": "PC-SCF", "quand": il_y_a(120), "detail": "requête déjà terminée (arrêtée, expirée…)"}]
    d = diag([pres()], {"PC-SCF": 1.0}, derniere=req(etat="arretee", message="x"), traces=trace)
    assert q(d, "reponses")["etat"] == "erreur" and "REFUSÉ une réponse de PC-SCF" in q(d, "reponses")["texte"]
    vieux = [{"evenement": "resultat_refuse", "machine": "PC-SCF", "quand": il_y_a(7200), "detail": "x"}]
    assert "REFUSÉ" not in q(diag([pres()], {"PC-SCF": 1.0}, derniere=req(), traces=vieux), "reponses")["texte"]        # plus de 30 min : ignoré


def test_age_en_texte():
    assert sd._age_texte(5) == "il y a 5 s" and sd._age_texte(300) == "il y a 5 min" and sd._age_texte(7200) == "il y a 2 h" and sd._age_texte(None) == "jamais"


# ------------------------------------------------------------------ route (MongoDB simulé)
CLE = "cle-sql-proprietaire-123"
UTIL = {"role": "admin", "email": "admin@test"}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("LOOIS_SQL_DISTANT_CLE", CLE)
    db = mongomock_motor.AsyncMongoMockClient()["test508"]

    async def identifier(_db, cle):
        return {"LK-scf": {"type": "client", "id": "k1", "code": "SCF"}}.get(cle or "")

    async def utilisateur():
        return UTIL

    api = APIRouter(prefix="/api")
    sd.setup_loois_sql_distant_routes(db=db, api=api, get_current_user=utilisateur, identifier_cle=identifier)
    app = FastAPI()
    app.include_router(api)
    UTIL["role"] = "admin"
    return TestClient(app), db


def poste(machine="PC-SCF"):
    return {"X-Loois-Cle": "LK-scf", "X-Loois-Poste": machine, "X-Loois-Base": "SCF"}


def test_route_diagnostic_de_bout_en_bout(env):
    import asyncio
    c, db = env
    # présence enregistrée (service allumé) mais AUCUN appel à la file : le cas de la capture
    asyncio.new_event_loop().run_until_complete(db.presences_logiciels.insert_one({"application": "LooisSyncService", "site": "SCF", "machine": "PC-SCF", "version": "1.9", "vu_le": datetime.now(timezone.utc).isoformat()}))
    rid = c.post("/api/admin/loois-sql/requetes", json={"client": "SCF", "sql": "select * from Krakatu"}).json()["id"]
    d = c.get("/api/admin/loois-sql/diagnostic", params={"client": "SCF"}).json()
    assert [x["cle"] for x in d["questions"]] == ["service", "reponses", "hfsql"]
    assert d["questions"][0]["etat"] == "erreur" and "n'INTERROGE PLUS" in d["questions"][0]["texte"]
    assert d["derniere_requete"]["id"] == rid and d["derniere_requete"]["etat"] == "attente"
    # la machine se met à l'écoute : question 1 passe au vert, et la reprise de l'écoute est tracée
    assert c.get("/api/loois-sql/poste/prochaine", headers=poste()).status_code == 200            # elle prend la requête
    d = c.get("/api/admin/loois-sql/diagnostic", params={"client": "SCF"}).json()
    assert d["questions"][0]["etat"] == "ok" and d["machines"][0]["ecoute"] is True
    evts = [t["evenement"] for t in d["trace"]]
    assert "ecoute" in evts and "prise" in evts
    # puis la réponse de HFSQL arrive
    assert c.post("/api/loois-sql/poste/resultat", headers=poste(), json={"id": rid, "ok": False, "message": "Erreur HFSQL 70114"}).status_code == 200
    d = c.get("/api/admin/loois-sql/diagnostic", params={"client": "SCF"}).json()
    assert d["questions"][1]["etat"] == "ok" and d["questions"][2]["etat"] == "erreur" and "70114" in d["questions"][2]["texte"]
    # accès : administrateur seulement ; client invalide refusé
    UTIL["role"] = "agent"
    assert c.get("/api/admin/loois-sql/diagnostic", params={"client": "SCF"}).status_code == 403
    UTIL["role"] = "admin"
    assert c.get("/api/admin/loois-sql/diagnostic", params={"client": "!!"}).status_code == 422
    assert "krakatu" not in str(d).lower()                                                           # jamais le texte SQL dans le diagnostic


def test_raison_du_silence_indiquee_par_le_service():
    # lot 509 : le service dit lui-même pourquoi il n'interroge pas la file
    f = pres(age=60); f["sql_distant"] = "Arrêté : aucune clé client sur ce poste (fichier controle_machine.json absent)"
    t = q(diag([f], {}), "service")
    assert t["etat"] == "erreur" and "RAISON INDIQUÉE PAR LE SERVICE" in t["texte"] and "controle_machine.json" in t["texte"]
    t = q(diag([pres(age=60)], {}), "service")                                          # ancien service : n'indique rien
    assert "n'indique pas la raison" in t["texte"]
    d = diag([f], {})
    assert d["machines"][0]["agent_sql"].startswith("Arrêté : aucune clé")
    # le champ est bien accepté et borné par le signal de présence
    from routes.versions_deployees import nettoyer_presence
    p = nettoyer_presence({"application": "LooisSyncService", "version": "1", "machine": "PC", "sql_distant": "x" * 500})
    assert len(p["sql_distant"]) == 200
