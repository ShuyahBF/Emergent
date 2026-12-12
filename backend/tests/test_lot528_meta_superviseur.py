"""Lot 528 — Meta visible et utilisable par l'administrateur / le superviseur.

1. La barre latérale de l'espace administration contient le lien /portal/meta (réservé admin/superviseur).
2. Les routes Meta donnent les trois modules à un admin/superviseur, mais gardent les réglages du client
   pour un utilisateur ordinaire.
"""
import asyncio
import os
import re

import pytest
from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_lien_meta_dans_la_barre_admin():
    src = open(os.path.join(DOSSIER, "frontend/src/components/PortalLayout.jsx"), encoding="utf-8").read()
    debut = src.index("const adminLinks = [")
    bloc = src[debut:src.index("\n];", debut)]
    ligne = [l for l in bloc.splitlines() if '"/portal/meta"' in l]
    assert ligne, "lien Meta absent de adminLinks"
    assert "adminOrSup: true" in ligne[0]


class FausseCollection:
    """find_one minimal sur une liste de documents (projection ignorée)."""

    def __init__(self, docs):
        self.docs = docs

    async def find_one(self, filtre, projection=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in filtre.items()):
                return dict(d)
        return None


class FausseBase:
    def __init__(self):
        self.users = FausseCollection([{"id": "client-1", "features": {"meta_pages": False}}])
        self.meta_integrations = FausseCollection([])


@pytest.mark.parametrize("role,attendu", [("superviseur", True), ("admin", True), ("client", False)])
def test_statut_meta_selon_le_role(role, attendu):
    from routes.meta import setup_meta_routes
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"id": "u-1", "role": role, "client_id": "client-1"}

    async def courant():
        return utilisateur

    async def reglages():
        return {}

    async def sauver(_):
        return None

    setup_meta_routes(db=FausseBase(), api=api, get_current_user=courant, get_current_admin=courant,
                      get_settings_doc=reglages, save_settings=sauver, public_base_url_fn=lambda r: "",
                      _normalize_features=lambda f: {k: bool(v) for k, v in (f or {}).items()})
    app.include_router(api)
    r = TestClient(app).get("/api/me/meta/status")
    assert r.status_code == 200, r.text
    assert r.json()["features"] == {"meta_pages": attendu, "meta_messenger": attendu, "meta_ads": attendu}
