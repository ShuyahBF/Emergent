"""Lot 675 — relais des mises à jour de Loois : filtrage des publications, adresses réécrites, aucun fichier inconnu (aucun accès réseau)."""
import httpx
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from routes import loois_relais_maj as R

SOURCE = R.PREFIXE_FICHIERS + "1.2.3.4/Loois.zip"
BRUTES = [
    {"tag_name": "1.2.3.4", "assets": [{"name": "Loois.zip", "size": 10, "browser_download_url": SOURCE},
                                       {"name": "autre.exe", "size": 1, "browser_download_url": SOURCE}]},
    {"tag_name": "9.9.9.9", "draft": True, "assets": [{"name": "Loois.zip", "size": 1, "browser_download_url": SOURCE}]},
    {"tag_name": "8.8.8.8", "assets": [{"name": "Loois.zip", "size": 1, "browser_download_url": "https://ailleurs.example/Loois.zip"}]},
]


def test_filtre_et_reecriture():
    utiles = R.publications_utiles(BRUTES)
    assert [p["tag_name"] for p in utiles] == ["1.2.3.4"]                       # ni brouillon, ni adresse étrangère
    liste = R.liste_pour_loois(utiles)
    assert [a["name"] for a in liste[0]["assets"]] == ["Loois.zip"]
    assert liste[0]["assets"][0]["browser_download_url"] == f"{R.ADRESSE_PUBLIQUE}/fichier/1.2.3.4/Loois.zip"
    assert R.trouver_fichier(utiles, "1.2.3.4", "Loois.zip") == SOURCE
    assert R.trouver_fichier(utiles, "1.2.3.4", "autre.exe") is None


def test_routes(monkeypatch):
    def amont(requete):
        if "api.github.com" in str(requete.url):
            return httpx.Response(200, json=BRUTES)
        assert str(requete.url) == SOURCE and requete.headers["range"] == "bytes=2-5"
        return httpx.Response(206, stream=httpx.ByteStream(b"2345"), headers={"content-range": "bytes 2-5/10", "content-length": "4"})

    vrai = httpx.AsyncClient
    monkeypatch.setattr(R.httpx, "AsyncClient", lambda **k: vrai(transport=httpx.MockTransport(amont), **k))
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_loois_relais_maj_routes(api=api, get_current_user=lambda: {"role": "client"})
    app.include_router(api)
    c = TestClient(app)
    assert c.get("/api/loois-maj/releases").json()[0]["tag_name"] == "1.2.3.4"
    r = c.get("/api/loois-maj/fichier/1.2.3.4/Loois.zip", headers={"Range": "bytes=2-5"})
    assert (r.status_code, r.content, r.headers["content-range"]) == (206, b"2345", "bytes 2-5/10")
    assert c.get("/api/loois-maj/fichier/1.2.3.4/autre.exe").status_code == 404
    assert c.get("/api/admin/loois-maj/etat").status_code == 403
