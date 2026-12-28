"""Lot 644 : Pollen-i sous /pollen-i — adresses relatives et variables séparées de celles de SAWALI."""
import inspect
import re
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pollen_i.depot import DepotMemoire, DepotMongo  # noqa: E402
from pollen_i.serveur import creer_application  # noqa: E402


def test_pages_et_routes_sous_le_prefixe():
    hote = FastAPI()
    hote.mount("/pollen-i", creer_application(DepotMemoire()))
    c = TestClient(hote)
    assert c.get("/pollen-i/api/sante").json()["ok"]
    assert c.get("/pollen-i/carte/leaflet.js").status_code == 200
    for page in ("tv", "suivre", "bulletin", "admin", "classe", "suivre-app"):
        r = c.get(f"/pollen-i/{page}")
        assert r.status_code == 200, page
        # aucune adresse partant de la racine : elle tomberait sur SAWALI
        assert not re.search(r"""["']/(api|carte|admin)\b""", r.text), page


def test_cluster_de_sawali_mais_base_polleni(monkeypatch):
    """Sans POLLENI_MONGO_URL, le cluster de SAWALI sert, dans la base « polleni » et jamais « sawali »."""
    monkeypatch.setenv("MONGO_URL", "mongodb://cluster-commun")
    monkeypatch.delenv("POLLENI_MONGO_URL", raising=False)
    assert TestClient(creer_application()).get("/api/sante").json()["base"] is True
    assert inspect.signature(DepotMongo.__init__).parameters["base"].default == "polleni"
