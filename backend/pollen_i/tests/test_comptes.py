"""Compte en ligne : création, connexion, sauvegarde protégée contre l'écrasement, photos, Google simulé, suppression."""
import base64
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pollen_i.depot import DepotMemoire  # noqa: E402
from pollen_i.serveur import creer_application  # noqa: E402

PREUVE = "a" * 64


def jeton_google(**champs):
    corps = {"iss": "accounts.google.com", "aud": "client", "exp": time.time() + 60, "sub": "g1", "email": "awa.badini@gmail.com",
             "email_verified": True, **champs}
    return "x." + base64.urlsafe_b64encode(json.dumps(corps).encode()).decode().rstrip("=") + ".y"


def test_grande_photo_reservee_platinium_et_libre(monkeypatch):
    """Lots 646 et 647 : environ 6 Mo pour PLATINIUM et LIBRE, environ 2 Mo pour les autres ; une photo démesurée reste refusée."""
    monkeypatch.delenv("LILUVINE_WA_HMAC", raising=False)
    monkeypatch.setenv("POLLENI_COMPTES_LIBRES", "70 00 00 01")
    c = TestClient(creer_application(DepotMemoire()))

    def entete(numero):
        return {"X-Jeton": c.post("/api/comptes", json={"identifiant": numero, "preuve": PREUVE, "accord_parent": True}).json()["jeton"]}

    libre, autre = entete("70 00 00 01"), entete("70 00 00 02")
    grande = {"contenu": "P" * 3_700_000}
    assert c.put("/api/comptes/photos/page.jpg", headers=libre, json=grande).status_code == 200
    assert c.put("/api/comptes/photos/page.jpg", headers=autre, json=grande).status_code == 413
    assert c.put("/api/comptes/photos/page.jpg", headers=autre, json={"contenu": "P" * 2_800_000}).status_code == 200
    assert c.put("/api/comptes/photos/page.jpg", headers=libre, json={"contenu": "P" * 8_000_001}).status_code == 422


def test_compte_et_synchronisation():
    c = TestClient(creer_application(DepotMemoire()))
    creation = {"identifiant": "70 00 00 00", "preuve": PREUVE, "accord_parent": True}
    assert c.post("/api/comptes", json={**creation, "accord_parent": False}).status_code == 422
    jeton = c.post("/api/comptes", json=creation).json()["jeton"]
    h = {"X-Jeton": jeton}
    assert c.post("/api/comptes", json=creation).status_code == 409
    assert c.post("/api/comptes/connexion", json={"identifiant": "+226 70000000", "preuve": PREUVE}).status_code == 200
    assert c.post("/api/comptes/connexion", json={"identifiant": "70000000", "preuve": "b" * 64}).status_code == 401
    assert c.get("/api/comptes/moi").status_code == 401

    assert c.put("/api/comptes/photos/p1.jpg", headers=h, json={"contenu": "P" * 30}).status_code == 200
    donnees = {"contenu": "D" * 30, "base_version": 0, "photos": ["p1.jpg"]}
    assert c.put("/api/comptes/donnees", headers=h, json=donnees).json() == {"version": 1}
    assert c.put("/api/comptes/donnees", headers=h, json=donnees).status_code == 409      # autre téléphone en retard
    assert c.get("/api/comptes/donnees", headers=h).json() == {"version": 1, "contenu": "D" * 30}
    assert c.get("/api/comptes/photos", headers=h).json() == {"photos": ["p1.jpg"]}
    c.put("/api/comptes/donnees", headers=h, json={**donnees, "base_version": 1, "photos": []})
    assert c.get("/api/comptes/photos/p1.jpg", headers=h).status_code == 404              # page supprimée : photo effacée

    assert c.post("/api/comptes/supprimer", headers=h, json={"preuve": "b" * 64}).status_code == 401
    assert c.post("/api/comptes/supprimer", headers=h, json={"preuve": PREUVE}).status_code == 200
    assert c.get("/api/comptes/moi", headers=h).status_code == 401


def test_google(monkeypatch):
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"id_token": jeton_google()}))
    c = TestClient(creer_application(DepotMemoire(), transport))
    assert c.get("/api/google/demarrer", follow_redirects=False).status_code == 503       # non configuré
    monkeypatch.setenv("POLLENI_GOOGLE_CLIENT_ID", "client")
    monkeypatch.setenv("POLLENI_GOOGLE_CLIENT_SECRET", "secret")

    def revenir(url):
        etat = parse_qs(urlparse(url).query)["state"][0]
        page = c.get("/api/auth/google/retour", params={"code": "x", "state": etat}).text
        return parse_qs(urlparse(re.search(r'href="(polleni://[^"]+)"', page).group(1).replace("&amp;", "&")).query)

    depart = c.get("/api/google/demarrer", follow_redirects=False).headers["location"]
    assert "prompt=select_account" in depart
    suggere = c.get("/api/google/demarrer", params={"indice": "awa.badini@gmail.com"}, follow_redirects=False).headers["location"]
    assert "login_hint=awa.badini%40gmail.com" in suggere and "prompt=" not in suggere
    assert revenir(depart) == {"erreur": ["aucun_compte"]}                                # aucun compte créé tout seul
    h = {"X-Jeton": c.post("/api/comptes", json={"identifiant": "awa.badini@gmail.com", "preuve": PREUVE, "accord_parent": True}).json()["jeton"]}
    assert revenir(c.post("/api/google/lier-url", headers=h).json()["url"]) == {"lie": ["1"]}
    code = revenir(depart)["code"][0]
    assert c.post("/api/google/echange", json={"code": code}).status_code == 200
    assert c.post("/api/google/echange", json={"code": code}).status_code == 401          # une seule utilisation
    assert c.post("/api/google/delier", headers=h, json={"preuve": PREUVE}).status_code == 200
    assert revenir(depart) == {"erreur": ["aucun_compte"]}
