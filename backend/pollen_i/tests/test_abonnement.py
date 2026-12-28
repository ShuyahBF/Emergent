"""Abonnements : réservés à un compte connecté, requête signée, messages de SAWALI rendus à l'apprenant."""
import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def test_relais_signe_et_compte_obligatoire(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    recus = []

    def sawali(r):
        brut = r.content.decode()
        attendu = hmac.new(b"cle-de-test", f"{r.headers['X-Timestamp']}.{brut}".encode(), hashlib.sha256).hexdigest()
        assert r.headers["X-Signature"] == attendu and r.headers["X-Emetteur"] == "polleni"
        recus.append((r.url.path, json.loads(brut)))
        if r.url.path.endswith("parrainage"):
            return httpx.Response(404, json={"detail": "Code de parrainage inconnu"})
        return httpx.Response(200, json={"formules": []})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(sawali)))
    assert c.get("/api/abonnement").status_code == 401 and not recus            # pas de compte : SAWALI n'est pas appelé
    jeton = c.post("/api/comptes", json={"identifiant": "70 00 00 01", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]
    h = {"X-Jeton": jeton}
    assert c.get("/api/abonnement", headers=h).json() == {"formules": []}
    chemin, corps = recus[-1]
    assert chemin == "/api/formules-plateformes/catalogue"
    assert corps["utilisateur"]["id"].startswith("polleni-") and corps["utilisateur"]["telephone"] == "22670000001"
    c.post("/api/abonnement/acheter", json={"formule_id": "polleni-365"}, headers=h)
    assert recus[-1][1]["retour"].startswith("https://") and recus[-1][1]["retour"].endswith("/abonnement/retour")
    r = c.post("/api/abonnement/parrainage", json={"code": "XX"}, headers=h)
    assert r.status_code == 404 and r.json()["detail"] == "Code de parrainage inconnu"
    assert c.get("/abonnement/retour").status_code == 200
