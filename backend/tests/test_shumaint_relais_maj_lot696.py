"""Lot 696 — relais des mises à jour de ShuMaint : seuls la fiche et les trois fichiers connus passent (aucun accès réseau)."""
import httpx
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from routes import shumaint_relais_maj as R


def test_relais(monkeypatch):
    demandes = []

    def amont(requete):
        demandes.append(str(requete.url))
        return httpx.Response(200, content=b"version=1.64.0")

    vrai = httpx.AsyncClient
    monkeypatch.setattr(R.httpx, "AsyncClient", lambda **k: vrai(transport=httpx.MockTransport(amont), **k))
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_shumaint_relais_maj_routes(api=api)
    app.include_router(api)
    c = TestClient(app)
    assert c.get("/api/shumaint-maj/version.txt?t=1").content == b"version=1.64.0"
    assert c.get("/api/shumaint-maj/versions/1.64.0/ShuMaint.exe").status_code == 200
    assert demandes == [R.RACINE + "/version.txt", R.RACINE + "/versions/1.64.0/ShuMaint.exe"]
    assert c.get("/api/shumaint-maj/versions/1.64.0/autre.exe").status_code == 404
    assert c.get("/api/shumaint-maj/versions/abc/ShuMaint.exe").status_code == 404
    assert len(demandes) == 2
