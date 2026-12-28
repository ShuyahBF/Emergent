"""Support SAWALI relayé : requête signée, numéro obligatoire, refus lisible."""
import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from pollen_i.serveur import creer_application

CLE = "cle-de-test"
VISITEUR = "a" * 32


def test_relais_signe_et_refus(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", CLE)
    recus, reponse = [], [200]

    def sawali(r):
        ts, brut = r.headers["x-timestamp"], r.content.decode()
        assert r.headers["x-emetteur"] == "polleni"
        assert r.headers["x-signature"] == hmac.new(CLE.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()
        recus.append((r.url.path, json.loads(brut)))
        return httpx.Response(reponse[0], json={"messages": []})

    c = TestClient(creer_application(transport=httpx.MockTransport(sawali)))
    assert c.get("/api/support/etat").json() == {"actif": True}
    base = {"visiteur": VISITEUR, "nom": "BADINI Awa", "texte": "Bonjour"}
    assert c.post("/api/support/messages", json=base).status_code == 422             # visiteur sans numéro
    assert not recus
    assert c.post("/api/support/messages", json={**base, "contact": "70 00 00 00"}).status_code == 200
    chemin, corps = recus[-1]
    assert chemin == "/api/support-plateforme/messages" and corps["utilisateur"]["telephone"] == "+22670000000"
    assert corps["utilisateur"]["role"] == "visiteur" and corps["utilisateur"]["id"] == f"polleni-{VISITEUR}"
    assert c.post("/api/support/fil", json={"visiteur": VISITEUR, "depuis": "2026-12-26", "marquer_lu": False}).status_code == 200
    assert recus[-1][1]["depuis"] == "2026-12-26" and recus[-1][1]["marquer_lu"] is False
    reponse[0] = 403
    refus = c.post("/api/support/fil", json={"visiteur": VISITEUR})
    assert refus.status_code == 503 and "activé" in refus.json()["detail"]
