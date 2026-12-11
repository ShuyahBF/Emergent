"""Lot 530 — Page Meta : fil Messenger, Ads (solde en FCFA, incidents, campagnes / ensembles / publicités).

Fonctions pures de meta_ads_outils + routes avec l'API Graph simulée (aucun réseau, aucun jeton réel).
"""
import json
import os

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import meta_ads_outils as mo
import routes.meta as meta

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VRAI_CLIENT = httpx.AsyncClient
TAUX = {"EUR": 655.957, "USD": 600.0}


# ---------------------------------------------------------------- fonctions pures
def test_montants_meta_selon_la_devise():
    assert mo.montant_meta("1234", "USD") == 12.34          # centimes
    assert mo.montant_meta("5000", "XOF") == 5000           # FCFA : pas de décimales
    assert mo.montant_meta(None, "USD") is None and mo.montant_meta("x", "USD") is None
    assert mo.en_unites_meta(5.5, "USD") == 550 and mo.en_unites_meta(2000, "XOF") == 2000


def test_statut_et_incident_de_paiement():
    assert mo.statut_compte(1, 0) == {"code": 1, "libelle": "Actif", "incident": False, "raison": "", "paiement": False}
    s = mo.statut_compte(3, 0)
    assert s["incident"] and s["paiement"] and "souffrance" in s["libelle"]
    s = mo.statut_compte(2, 3)
    assert s["incident"] and s["paiement"] and "paiement" in s["raison"]


def test_resume_compte_en_fcfa():
    r = mo.resume_compte({"id": "act_1", "name": "Sawali", "currency": "USD", "account_status": 1,
                          "balance": "1500", "amount_spent": "10000", "spend_cap": "50000"}, TAUX)
    assert r["solde"] == {"valeur": 15.0, "fcfa": 9000}
    assert r["depense_totale"] == {"valeur": 100.0, "fcfa": 60000}
    assert r["reste_plafond"] == {"valeur": 400.0, "fcfa": 240000}
    assert r["taux_fcfa"] == 600.0 and r["statut"]["incident"] is False
    sans_plafond = mo.resume_compte({"currency": "EUR", "spend_cap": "0", "amount_spent": "100"}, TAUX)
    assert sans_plafond["plafond"] is None and sans_plafond["reste_plafond"] is None
    assert sans_plafond["depense_totale"]["fcfa"] == 656                 # 1 € = 655,957 FCFA


# ---------------------------------------------------------------- routes (Graph simulé)
class Col:
    def __init__(self, docs):
        self.docs = docs

    async def find_one(self, filtre, projection=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in filtre.items()):
                return dict(d)
        return None


class Base:
    def __init__(self):
        self.users = Col([{"id": "t1", "features": {"meta_pages": True, "meta_messenger": True, "meta_ads": True}}])
        self.meta_integrations = Col([{"tenant_id": "t1", "meta_user": {"long_lived_user_access_token": "jeton-u"},
                                       "pages": [{"page_id": "P1", "page_access_token": "jeton-p"}]}])
        self.settings = Col([{"_id": "services_renouveler", "taux": {"USD": 610}}])


def _client(graph, monkeypatch):
    monkeypatch.setattr(meta.httpx, "AsyncClient", lambda **k: VRAI_CLIENT(transport=httpx.MockTransport(graph)))
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def courant():
        return {"id": "t1", "role": "client"}

    async def reglages():
        return {"meta_graph_version": "v25.0"}

    async def sauver(_):
        return None

    meta.setup_meta_routes(db=Base(), api=api, get_current_user=courant, get_current_admin=courant,
                           get_settings_doc=reglages, save_settings=sauver, public_base_url_fn=lambda r: "",
                           _normalize_features=lambda f: {k: bool(v) for k, v in (f or {}).items()})
    app.include_router(api)
    return TestClient(app)


def test_fil_messenger_et_erreur_24h(monkeypatch):
    def graph(req):
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "m2", "message": "Bonjour"}]})
        return httpx.Response(400, json={"error": {"code": 10, "error_subcode": 2018278, "message": "outside window"}})
    c = _client(graph, monkeypatch)
    r = c.get("/api/me/meta/messenger/conversations/t_9/messages?page_id=P1")
    assert r.status_code == 200 and r.json()["data"][0]["message"] == "Bonjour"
    r = c.post("/api/me/meta/messenger/send", json={"page_id": "P1", "recipient_id": "U1", "text": "Merci"})
    assert r.status_code == 502 and "24 h" in r.json()["detail"]


def test_resume_compte_route_avec_taux_regle(monkeypatch):
    def graph(req):
        champs = req.url.params.get("fields")
        if champs == "funding_source_details":
            return httpx.Response(400, json={"error": {"code": 200, "message": "no permission"}})
        return httpx.Response(200, json={"id": "act_1", "name": "Sawali", "currency": "USD", "account_status": 9,
                                         "balance": "2000", "amount_spent": "3000", "spend_cap": "0"})
    r = _client(graph, monkeypatch).get("/api/me/meta/ads/accounts/act_1/resume")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["solde"] == {"valeur": 20.0, "fcfa": 12200}           # taux saisi : 610 FCFA pour 1 USD
    assert d["statut"]["paiement"] is True and d["moyen_paiement"] is None


def test_creation_ensemble_et_publicite(monkeypatch):
    vus = []

    def graph(req):
        corps = dict(httpx.QueryParams(req.content.decode())) if req.method == "POST" else {}
        vus.append((req.url.path, corps))
        return httpx.Response(200, json={"id": "X" + str(len(vus))})
    c = _client(graph, monkeypatch)
    r = c.post("/api/me/meta/ads/adsets", json={"ad_account_id": "act_1", "campaign_id": "C1", "name": "Ouaga",
                                                 "objective": "OUTCOME_AWARENESS", "daily_budget": 5.5,
                                                 "currency": "USD", "countries": ["bf", "ci"], "age_min": 20, "age_max": 45})
    assert r.status_code == 200, r.text
    chemin, corps = vus[-1]
    assert chemin == "/v25.0/act_1/adsets" and corps["daily_budget"] == "550" and corps["status"] == "PAUSED"
    assert corps["optimization_goal"] == "REACH"
    assert json.loads(corps["targeting"])["geo_locations"]["countries"] == ["BF", "CI"]
    r = c.post("/api/me/meta/ads/ads", json={"ad_account_id": "act_1", "adset_id": "S1", "page_id": "P1", "name": "Pub",
                                              "message": "Venez", "link": "https://sawalismartsystems.com"})
    assert r.status_code == 200 and r.json()["creative_id"]
    assert vus[-2][0] == "/v25.0/act_1/adcreatives" and vus[-1][0] == "/v25.0/act_1/ads"
    assert json.loads(vus[-2][1]["object_story_spec"])["page_id"] == "P1"
    r = c.post("/api/me/meta/ads/campaigns", json={"ad_account_id": "act_1", "name": "Camp", "objective": "OUTCOME_TRAFFIC"})
    assert r.status_code == 200 and vus[-1][1]["is_adset_budget_sharing_enabled"] == "false"


def test_interface_un_seul_actualiser_et_comptes_en_gras():
    src = open(os.path.join(DOSSIER, "frontend/src/pages/portal/MetaIntegration.jsx"), encoding="utf-8").read()
    assert src.count(">Actualiser<") + src.count("/> Actualiser") == 1
    assert "function FilMessenger" in src and "/me/meta/messenger/send" in src
    assert 'data-testid="meta-ads-account-select"' in src and "font-bold text-blue-950" in src   # lot 531 : liste personnalisée
    assert "function CampagnesAds" in src and "function EnsemblesAds" in src and "function PublicitesAds" in src
