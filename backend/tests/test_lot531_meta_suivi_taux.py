"""Lot 531 — Messenger (accusés distribution / lecture), erreur 4841021, filtres de campagnes, taux FCFA synchronisés."""
import asyncio
import os

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import routes.meta as meta
import routes.services_renouveler as sr

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VRAI_CLIENT = httpx.AsyncClient


# ---------------------------------------------------------------- fonctions pures
def test_accuses_depuis_evenement():
    lu = meta.accuses_depuis_evenement({"sender": {"id": "U1"}, "recipient": {"id": "P1"}, "read": {"watermark": 1700000000000}})
    assert lu == {"psid": "U1", "champ": "lu_jusqu", "filigrane": 1700000000000}
    livre = meta.accuses_depuis_evenement({"sender": {"id": "U1"}, "delivery": {"watermark": "1700000000001", "mids": ["m"]}})
    assert livre["champ"] == "livre_jusqu" and livre["filigrane"] == 1700000000001
    assert meta.accuses_depuis_evenement({"sender": {"id": "U1"}, "message": {"text": "Bonjour"}}) is None
    assert "message_reads" in meta.CHAMPS_ABONNEMENT_PAGE and "message_deliveries" in meta.CHAMPS_ABONNEMENT_PAGE


def test_taux_depuis_le_cours_du_marche():
    t = sr.taux_depuis_marche({"XOF": 560.5, "GBP": 0.75, "EUR": 0.85}, ["USD", "EUR", "GBP", "XOF", "JPY"])
    assert t == {"USD": 560.5, "GBP": round(560.5 / 0.75, 4)}            # euro fixe, XOF ignoré, JPY sans cours
    assert sr.taux_depuis_marche({}, ["USD"]) == {}


class Col:
    def __init__(self, docs=None):
        self.docs = docs or []

    async def find_one(self, filtre, projection=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in filtre.items()):
                return dict(d)
        return None

    async def update_one(self, filtre, maj, upsert=False):
        doc = next((d for d in self.docs if all(d.get(k) == v for k, v in filtre.items())), None)
        if doc is None:
            doc = dict(filtre)
            self.docs.append(doc)
        doc.update(maj.get("$set", {}))


def test_synchroniser_taux_garde_l_euro_fixe():
    class Base:
        settings = Col([{"_id": "services_renouveler", "taux": {"EUR": 655.957, "USD": 600}}])

    async def lancer():
        transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"rates": {"XOF": 571.25, "EUR": 0.87},
                                                                             "time_last_update_utc": "Fri, 11 Dec 2026"}))
        async with VRAI_CLIENT(transport=transport) as c:
            return await sr.synchroniser_taux(Base(), client=c)
    res = asyncio.run(lancer())
    assert res["taux"]["USD"] == 571.25 and res["taux"]["EUR"] == 655.957
    assert Base.settings.docs[0]["taux_maj"]["source"].startswith("open.er-api.com")


# ---------------------------------------------------------------- routes (Graph simulé)
class Base:
    def __init__(self):
        self.users = Col([{"id": "t1", "features": {"meta_messenger": True, "meta_ads": True}}])
        self.meta_integrations = Col([{"tenant_id": "t1", "meta_user": {"long_lived_user_access_token": "u"},
                                       "pages": [{"page_id": "P1", "page_access_token": "p"}]}])
        self.meta_messenger_accuses = Col([{"tenant_id": "t1", "page_id": "P1", "psid": "U1",
                                            "livre_jusqu": 1765400000000, "lu_jusqu": 1765300000000}])


def _client(graph, monkeypatch, base):
    monkeypatch.setattr(meta.httpx, "AsyncClient", lambda **k: VRAI_CLIENT(transport=httpx.MockTransport(graph)))
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def courant():
        return {"id": "t1", "role": "client"}

    async def reglages():
        return {"meta_graph_version": "v25.0"}

    async def sauver(_):
        return None

    meta.setup_meta_routes(db=base, api=api, get_current_user=courant, get_current_admin=courant,
                           get_settings_doc=reglages, save_settings=sauver, public_base_url_fn=lambda r: "",
                           _normalize_features=lambda f: {k: bool(v) for k, v in (f or {}).items()})
    app.include_router(api)
    return TestClient(app)


def test_conversations_avec_accuses_et_reabonnement_unique(monkeypatch):
    vus = []

    def graph(req):
        vus.append((req.method, req.url.path))
        if req.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"data": [{"id": "t_1", "unread_count": 2, "participants": {"data": [
            {"id": "P1", "name": "Page"}, {"id": "U1", "name": "Awa"}]}}]})
    base = Base()
    c = _client(graph, monkeypatch, base)
    r = c.get("/api/me/meta/messenger/conversations?page_id=P1")
    assert r.status_code == 200, r.text
    acc = r.json()["data"][0]["accuses"]              # (le faux stockage ignore la projection : on compare les 2 champs)
    assert (acc["livre_jusqu"], acc["lu_jusqu"]) == (1765400000000, 1765300000000)
    assert ("POST", "/v25.0/P1/subscribed_apps") in vus
    c.get("/api/me/meta/messenger/conversations?page_id=P1")
    assert sum(1 for v in vus if v[0] == "POST") == 1                    # ré-abonnement fait une seule fois


def test_refus_4841021_explique(monkeypatch):
    def graph(req):
        return httpx.Response(400, json={"error": {"code": 200, "error_subcode": 4841021, "message": "Permissions error"}})
    r = _client(graph, monkeypatch, Base()).post("/api/me/meta/ads/objets/C1/status", json={"status": "PAUSED"})
    assert r.status_code == 502 and "Booster la publication" in r.json()["detail"]


def test_interface_lot531():
    src = open(os.path.join(DOSSIER, "frontend/src/pages/portal/MetaIntegration.jsx"), encoding="utf-8").read()
    assert "function ListeComptesAds" in src and "function Coches" in src and "function familleCampagne" in src
    assert 'data-testid="meta-ads-filtres"' in src and "Vous :" in src
    ui = open(os.path.join(DOSSIER, "frontend/src/pages/admin/sections/ServicesRenouvelerSection.jsx"), encoding="utf-8").read()
    assert "/admin/services-renouveler/taux/synchroniser" in ui
