"""Lecture des pages : requête signée vers SAWALI (simulé), quota par téléphone, rien de compté en cas d'échec."""
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pollen_i.depot import DepotMemoire  # noqa: E402
from pollen_i.serveur import creer_application  # noqa: E402


def test_lecture_et_quota(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle")
    monkeypatch.setenv("OCR_PAGES_PAR_MOIS", "1")
    reponses = [httpx.Response(502), httpx.Response(200, json={"texte": "Chapitre 1"})]
    transport = httpx.MockTransport(lambda requete: reponses.pop(0))
    c = TestClient(creer_application(DepotMemoire(), transport))
    page = {"appareil": "a" * 32, "image": "A" * 200}
    assert c.post("/api/ocr", json=page).status_code == 502           # échec : la page n'est pas comptée
    assert c.post("/api/ocr", json=page).json() == {"texte": "Chapitre 1", "reste": 0}
    assert c.post("/api/ocr", json=page).status_code == 429
