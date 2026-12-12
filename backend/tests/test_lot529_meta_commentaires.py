"""Lot 529 — Page Meta : erreurs de Facebook expliquées et commentaires des posts.

Le transport HTTP vers graph.facebook.com est simulé : aucun réseau, aucun jeton réel.
"""
import os

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import routes.meta as meta

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VRAI_CLIENT = httpx.AsyncClient


class FausseCollection:
    def __init__(self, docs):
        self.docs = docs

    async def find_one(self, filtre, projection=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in filtre.items()):
                return dict(d)
        return None


class FausseBase:
    def __init__(self):
        self.users = FausseCollection([{"id": "t1", "features": {"meta_pages": True}}])
        self.meta_integrations = FausseCollection([{"tenant_id": "t1", "pages": [
            {"page_id": "P1", "name": "Page", "page_access_token": "jeton-page-test"}]}])


def _client(repondre, monkeypatch):
    """Application avec les routes Meta ; `repondre(requete)` joue le rôle de l'API Graph."""
    monkeypatch.setattr(meta.httpx, "AsyncClient",
                        lambda **k: VRAI_CLIENT(transport=httpx.MockTransport(repondre)))
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def courant():
        return {"id": "t1", "role": "client"}

    async def reglages():
        return {"meta_graph_version": "v25.0"}

    async def sauver(_):
        return None

    meta.setup_meta_routes(db=FausseBase(), api=api, get_current_user=courant, get_current_admin=courant,
                           get_settings_doc=reglages, save_settings=sauver, public_base_url_fn=lambda r: "",
                           _normalize_features=lambda f: {k: bool(v) for k, v in (f or {}).items()})
    app.include_router(api)
    return TestClient(app)


def test_jeton_expire_message_clair_et_journal(monkeypatch, caplog):
    def graph(req):
        return httpx.Response(400, json={"error": {"code": 190, "error_subcode": 463,
                                                   "message": "Error validating access token: Session has expired"}})
    with caplog.at_level("WARNING", logger="sawali.meta"):
        r = _client(graph, monkeypatch).get("/api/me/meta/pages/P1/posts")
    assert r.status_code == 502
    assert "Déconnecter" in r.json()["detail"] and "expired" in r.json()["detail"]
    journal = " ".join(m.getMessage() for m in caplog.records)
    assert "code=190" in journal and "P1/feed" in journal
    assert "jeton-page-test" not in journal                 # le jeton n'est jamais journalisé


def test_permission_manquante(monkeypatch):
    def graph(req):
        return httpx.Response(403, json={"error": {"code": 10, "message": "requires pages_read_engagement"}})
    r = _client(graph, monkeypatch).get("/api/me/meta/pages/P1/posts")
    assert r.status_code == 502 and "Permission Facebook manquante" in r.json()["detail"]


def test_commentaires_et_reponse(monkeypatch):
    vus = []

    def graph(req):
        vus.append((req.method, req.url.path))
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "C1", "message": "Bravo", "from": {"name": "Awa"}}]})
        return httpx.Response(200, json={"id": "C1_R1"})
    c = _client(graph, monkeypatch)
    r = c.get("/api/me/meta/pages/P1/posts/P1_9/comments")
    assert r.status_code == 200 and r.json()["data"][0]["message"] == "Bravo"
    r = c.post("/api/me/meta/pages/P1/comments/C1/reply", json={"message": "Merci !"})
    assert r.status_code == 200
    assert ("GET", "/v25.0/P1_9/comments") in vus and ("POST", "/v25.0/C1/comments") in vus


def test_interface_bouton_commentaires_et_erreur_affichee():
    src = open(os.path.join(DOSSIER, "frontend/src/pages/portal/MetaIntegration.jsx"), encoding="utf-8").read()
    assert "function CommentairesPost" in src
    assert "/comments?limit=50" in src and "/reply`" in src
    assert 'data-testid="meta-posts-erreur"' in src
