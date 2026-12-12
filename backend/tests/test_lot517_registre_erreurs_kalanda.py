"""Lot 517 — le Registre des erreurs rouvert au serveur WebDev du propriétaire (Kalanda), sans risque d'inondation.

1. Exemption de liste noire : seulement pour /api/errors/ingest et seulement pour les adresses autorisées.
2. Doublons : un rapport identique renvoyé dans les 10 min reçoit « OK » avec le numéro du premier, sans nouvelle fiche.
3. Frein : au plus 30 nouvelles fiches par minute et par adresse, puis 429 + Retry-After.
4. Réglages en cache 15 s, vidé quand l'admin change la pause (la pause s'applique tout de suite).
MongoDB simulé. Lancer : cd backend && python -m pytest tests/test_lot517_registre_erreurs_kalanda.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")
from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.error_registry as er  # noqa: E402
from routes.iter42d_incidents_and_lookup import attach_iter42d_routes  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
KALANDA = {"X-Forwarded-For": "185.124.200.63"}


@pytest.fixture(autouse=True)
def memoire_vide(monkeypatch):
    """Chaque test part de caches vides (doublons, débit, réglages)."""
    monkeypatch.delenv("ERRORS_INGEST_IPS_AUTORISEES", raising=False)
    er._doublons.clear()
    er._debit.clear()
    er.vider_cache_reglages()
    er._reglages["valeur"] = None
    yield


def construire():
    db = mongomock_motor.AsyncMongoMockClient()[f"t517_{id(object())}"]
    api = APIRouter(prefix="/api")

    async def admin():
        return {"email": "admin@test"}

    async def officine():
        return {}

    attach_iter42d_routes(api, db=db, get_current_admin=admin, get_current_officine=officine)
    er.attach_error_registry_routes(api=api, db=db, get_current_user=lambda: {})
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), db


def _rapport(motif="Division par zéro", appli="Aizenta"):
    return {"Erreur": {"Motif": motif, "CodeApplicatif": appli, "Code_Client": "PH01", "StatutEnCours": "exception"}}


# ------------------------------------------------------------------ 1. exemption de liste noire
def test_exemption_limitee_au_registre_et_aux_adresses_autorisees(monkeypatch):
    assert er.exemptee_liste_noire("/api/errors/ingest", "185.124.200.63") is True
    assert er.exemptee_liste_noire("/api/errors/ingest/", "185.124.200.63") is True
    assert er.exemptee_liste_noire("/api/me/errors", "185.124.200.63") is False         # le reste de l'API reste fermé
    assert er.exemptee_liste_noire("/api/users/me", "185.124.200.63") is False
    assert er.exemptee_liste_noire("/api/errors/ingest", "203.0.113.9") is False         # autre adresse bloquée
    monkeypatch.setenv("ERRORS_INGEST_IPS_AUTORISEES", "203.0.113.9, 198.51.100.1")
    assert er.exemptee_liste_noire("/api/errors/ingest", "203.0.113.9") is True
    assert er.exemptee_liste_noire("/api/errors/ingest", "185.124.200.63") is False


def test_exemption_branchee_dans_le_filtre_ip():
    serveur = (RACINE / "server.py").read_text(encoding="utf-8")
    assert "if exemptee_liste_noire(path, client_ip):" in serveur


# ------------------------------------------------------------------ 2. doublons
def test_renvoi_identique_ok_sans_nouvelle_fiche():
    c, db = construire()
    r1 = c.post("/api/errors/ingest", json=_rapport(), headers=KALANDA).json()
    assert r1["ok"] is True and "doublon" not in r1
    for _ in range(20):                                  # le service WebDev renvoie en boucle
        r = c.post("/api/errors/ingest", json=_rapport(), headers=KALANDA).json()
        assert r == {"ok": True, "id": r1["id"], "number": r1["number"], "doublon": True}
    import asyncio
    assert asyncio.get_event_loop().run_until_complete(db.error_registry.count_documents({})) == 1
    # un rapport DIFFÉRENT est bien enregistré
    r2 = c.post("/api/errors/ingest", json=_rapport(motif="Fichier introuvable"), headers=KALANDA).json()
    assert "doublon" not in r2 and r2["number"] != r1["number"]


def test_doublon_oublie_apres_10_minutes():
    emp = er.empreinte_rapport("1.2.3.4", {"Motif": "x", "CodeApplicatif": "Biolog"})
    er.noter_rapport(emp, "id1", "ERR-1", maintenant=1000.0)
    assert er.doublon_recent(emp, maintenant=1000.0 + 599)["number"] == "ERR-1"
    assert er.doublon_recent(emp, maintenant=1000.0 + 601) is None
    # les numéros et dates d'envoi n'entrent pas dans l'empreinte
    assert emp == er.empreinte_rapport("1.2.3.4", {"Motif": "x", "CodeApplicatif": "Biolog", "IDTicketDemnde": "autre",
                                                   "DateHeure_Création": "2026-12-09"})


# ------------------------------------------------------------------ 3. frein
def test_frein_30_nouvelles_fiches_par_minute():
    c, _ = construire()
    for i in range(er.MAX_NOUVELLES_PAR_MINUTE):
        assert c.post("/api/errors/ingest", json=_rapport(motif=f"erreur {i}"), headers=KALANDA).status_code == 200
    r = c.post("/api/errors/ingest", json=_rapport(motif="une de trop"), headers=KALANDA)
    assert r.status_code == 429 and r.headers["retry-after"] == "60"
    # un renvoi d'un rapport déjà reçu reste « OK » même quand le frein est atteint
    assert c.post("/api/errors/ingest", json=_rapport(motif="erreur 0"), headers=KALANDA).json()["doublon"] is True
    # une autre adresse n'est pas freinée
    assert c.post("/api/errors/ingest", json=_rapport(motif="autre"), headers={"X-Forwarded-For": "198.51.100.7"}).status_code == 200


def test_frein_libere_apres_une_minute():
    for _ in range(er.MAX_NOUVELLES_PAR_MINUTE):
        er.noter_debit("9.9.9.9", maintenant=100.0)
    assert er.debit_depasse("9.9.9.9", maintenant=130.0) is True
    assert er.debit_depasse("9.9.9.9", maintenant=161.0) is False


# ------------------------------------------------------------------ 4. réglages en cache, pause immédiate
def test_pause_appliquee_immediatement_malgre_le_cache():
    c, _ = construire()
    assert c.post("/api/errors/ingest", json=_rapport(), headers=KALANDA).status_code == 200   # réglages mis en cache
    c.put("/api/admin/errors-webhook/pause", json={"pause": True})
    r = c.post("/api/errors/ingest", json=_rapport(motif="pendant la pause"), headers=KALANDA)
    assert r.status_code == 503
    c.put("/api/admin/errors-webhook/pause", json={"pause": False})
    assert c.post("/api/errors/ingest", json=_rapport(motif="après la pause"), headers=KALANDA).status_code == 200


def test_jeton_toujours_exige():
    c, db = construire()
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        db.settings.update_one({"_id": "global"}, {"$set": {"errors_webhook_token": "secret-test"}}, upsert=True))
    assert c.post("/api/errors/ingest", json=_rapport(), headers=KALANDA).status_code == 401
    ok = c.post("/api/errors/ingest", json=_rapport(), headers={**KALANDA, "Authorization": "Bearer secret-test"})
    assert ok.status_code == 200
