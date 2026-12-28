"""Formule PLATINIUM : réservée, plafonnée, schéma contrôlé."""
import json

import httpx
from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.platinium import controler
from pollen_i.serveur import creer_application


def test_schema_controle():
    brut = 'voici {"titre":"Eau","elements":[{"type":"boite","x":-5,"y":200,"l":1,"h":1,"texte":"Mer"},{"type":"script","x":1},{"type":"fleche","x":1,"y":2,"x2":3,"y2":4}]}'
    s = controler(brut)
    assert [e["type"] for e in s["elements"]] == ["boite", "fleche"]
    assert s["elements"][0]["x"] == 0 and s["elements"][0]["y"] == 100 and s["elements"][0]["l"] == 5
    assert controler("rien") is None


def test_reserve_a_platinium(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    monkeypatch.setenv("POLLENI_ANTHROPIC_API_KEY", "cle-ia-de-test")
    monkeypatch.setenv("PLATINIUM_IA_PAR_MOIS", "2")
    niveau = {"n": "pro"}

    def reseau(r):
        if "anthropic" in str(r.url):
            return httpx.Response(200, json={"content": [{"type": "text", "text": "Voici l'explication."}]})
        return httpx.Response(200, json={"niveau": niveau["n"], "expire_le": None, "blocage": False, "essai_jours": 10})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(reseau)))
    corps = {"appareil": "a" * 32, "matiere": "SVT", "cours": "Le soleil chauffe la mer.", "selection": "le soleil"}
    assert c.post("/api/platinium/expliquer", json=corps).status_code == 401
    h = {"X-Jeton": c.post("/api/comptes", json={"identifiant": "70000011", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}
    assert c.post("/api/platinium/expliquer", json=corps, headers=h).status_code == 402
    niveau["n"] = "platinium"
    for _ in range(2):
        assert c.post("/api/platinium/expliquer", json=corps, headers=h).json() == {"explication": "Voici l'explication."}
    assert c.post("/api/platinium/expliquer", json=corps, headers=h).status_code == 429
