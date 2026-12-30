"""Lot 683 — historique à distance : numéros autorisés, commande WhatsApp, file servie au service Loois."""
import asyncio
from datetime import date

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import historique_distant as hd
from routes.historique_distant import setup_historique_distant_routes


def test_fiche_autorisee_toujours_limitee_a_des_cliniques():
    f = hd.nettoyer_autorise({"numero": "+226 00 00 00 11", "identite": "BADINI Awa", "clients": "phl, cmc", "expire": "2026-12-30"})
    assert f["clients"] == ["CMC", "PHL"] and f["avec_details"] is False
    assert hd.valide(f, date(2026, 12, 30)) and not hd.valide(f, date(2026, 12, 31)) and not hd.valide({**f, "actif": False}, date(2026, 12, 1))
    with pytest.raises(ValueError):
        hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": ""})


def test_commande_whatsapp():
    d = hd.analyser("Historique PHL 01/12/2026 30/12/2026 2 PDF sans détails")
    assert d == {"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30", "type": 2, "format": "pdf", "details": False}
    assert hd.analyser("historique PHL hier 30/12/2026") is None and hd.analyser("historique PHL 01/12/2026 30/12/2026 bientôt") is None


def test_numero_clinique_et_details_controles():
    async def scenario():
        db = AsyncMongoMockClient()["t683"]
        assert await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026") is None      # inconnu : silence
        await db["histo_autorises"].insert_one(hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"}))
        assert "pas autorisé" in await hd.traiter_whatsapp(db, "22600000011", "historique CMC 01/12/2026 30/12/2026")
        assert "détails ne sont pas permis" in await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026 avec détails")
        assert "Demande enregistrée" in await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026 2 pdf")
        d = await db["histo_demandes"].find_one({})
        assert (d["client"], d["details"], d["etat"]) == ("PHL", False, "attente")
        assert await hd.traiter_whatsapp(db, "22600000011", "bonjour") is None
    asyncio.run(scenario())


def test_file_du_service_et_fichier():
    db = AsyncMongoMockClient()["t683b"]
    envois = []

    async def cle(_db, recue):
        return {"type": "client"} if recue == "CLE" else None

    async def media(to, kind, **kw):
        envois.append((to, kw["filename"], kw["public_url"]))
        return {"ok": True}

    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=cle, wa_send_media=media)
    app = FastAPI()
    app.include_router(api)
    with TestClient(app) as c:
        assert c.post("/api/admin/historique-distant/autorises", json={"numero": "00000011", "identite": "BADINI Awa"}).status_code == 422
        ident = c.post("/api/admin/historique-distant/demandes", json={"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30", "format": "pdf"}).json()["id"]
        poste = {"X-Loois-Cle": "CLE", "X-Loois-Poste": "XERVEUR", "X-Loois-Base": "PHL"}
        assert c.get("/api/loois-histo/poste/prochaine", headers={**poste, "X-Loois-Cle": "autre"}).status_code == 401
        assert c.get("/api/loois-histo/poste/prochaine", headers={**poste, "X-Loois-Base": "CMC"}).status_code == 204
        assert c.get("/api/loois-histo/poste/prochaine", headers=poste).json()["id"] == ident
        assert c.get("/api/loois-histo/poste/prochaine", headers=poste).status_code == 204
        assert c.post(f"/api/loois-histo/poste/resultat/{ident}", headers=poste, content=b"%PDF-1.4 essai").json() == {"ok": True}
        r = c.get(f"/api/admin/historique-distant/demandes/{ident}/fichier")
        assert r.content.startswith(b"%PDF") and "Historique_PHL_20261201_20261230_0.pdf" in r.headers["content-disposition"]
        assert c.get("/api/public/historique-distant/faux.9999999999.x").status_code == 404


def test_boutons_mobile_selon_le_numero_rattache():
    """Lot 684 : sans numéro (ou caissier) le téléphone garde sa fabrication ; la clinique et les détails viennent du serveur."""
    db = AsyncMongoMockClient()["t684"]
    seance = {"appareil": {"id": "a1", "client_code": "PHL"}, "d": {"caisse": True, "voir_tous_les_recus": True}}
    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    session_android=lambda: seance)
    app = FastAPI()
    app.include_router(api)
    corps = {"client": "CMC", "debut": "2026-12-01", "fin": "2026-12-30", "format": "excel", "details": True}
    with TestClient(app) as c:
        assert c.post("/api/android/historique", json=corps).json() == {"actif": False}
        seance["appareil"]["numero_historique"] = "00000011"
        assert c.post("/api/android/historique", json=corps).status_code == 403
        c.post("/api/admin/historique-distant/autorises", json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"})
        ident = c.post("/api/android/historique", json=corps).json()["id"]
        assert c.get(f"/api/android/historique/{ident}").json()["etat"] == "attente"
        d = asyncio.run(db["histo_demandes"].find_one({"id": ident}))
        assert (d["client"], d["details"], d["demandeur"]) == ("PHL", False, "android:a1")
        seance["d"]["voir_tous_les_recus"] = False
        assert c.post("/api/android/historique", json=corps).json() == {"actif": False}
