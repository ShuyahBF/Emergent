"""Administration : second facteur (paramétrable) et entrée par le compte Google désigné."""
import re
import time

import httpx
from fastapi.testclient import TestClient

from pollen_i import totp
from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def test_totp_reference_rfc_et_rejeu():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"                     # « 12345678901234567890 » (RFC 6238)
    assert totp.code(secret, 59 // 30) == "287082"
    assert totp.verifier(secret, "287082", 0, 59) == 1
    assert totp.verifier(secret, "287082", 1, 59) is None            # jamais deux fois


def test_parcours_second_facteur_et_google(monkeypatch):
    monkeypatch.setenv("POLLENI_IDENTITE_CLE", "cle-de-test-assez-longue")
    monkeypatch.setenv("POLLENI_SUPER_ADMIN", "70000000")
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    monkeypatch.setenv("POLLENI_GOOGLE_CLIENT_ID", "client")
    monkeypatch.setenv("POLLENI_GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.delenv("POLLENI_SECOND_FACTEUR", raising=False)
    monkeypatch.delenv("POLLENI_SUPER_ADMIN_GOOGLE", raising=False)
    envois = []

    def reseau(r):
        envois.append(r.content.decode())
        return httpx.Response(200, json={"ok": True})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(reseau)))

    def code_whatsapp():
        assert c.post("/api/admin/code").status_code == 200
        return re.findall(r"(?<!\d)\d{6}(?!\d)", envois[-1])[0]

    h = {"X-Admin": c.post("/api/admin/connexion", json={"code": code_whatsapp()}).json()["jeton"]}
    secret = c.post("/api/admin/second-facteur/preparer", headers=h).json()["secret"]
    pas = int(time.time() // 30)
    secours = c.post("/api/admin/second-facteur/activer", json={"code": totp.code(secret, pas)}, headers=h).json()["codes_de_secours"]
    # Enregistrer les réglages n'efface pas le second facteur
    assert c.put("/api/admin/reglages", json={"regles": False, "parent_couvert": True}, headers=h).status_code == 200
    assert c.get("/api/admin/second-facteur", headers=h).json()["actif"] is True

    # Le code WhatsApp seul ne suffit plus ; un code de secours sert une fois
    monkeypatch.setattr(time, "time", lambda reel=time.time(): reel + 120)
    wa = code_whatsapp()
    assert c.post("/api/admin/connexion", json={"code": wa}).json() == {"second_facteur": True}
    assert c.post("/api/admin/connexion", json={"code": wa, "totp": "000000-faux"}).status_code == 401
    assert "jeton" in c.post("/api/admin/connexion", json={"code": wa, "totp": secours[0]}).json()

    # Google : refusé tant que l'e-mail n'est pas désigné, puis billet à usage unique avec second facteur
    assert c.get("/api/admin/config").json() == {"google": False}
    monkeypatch.setenv("POLLENI_SUPER_ADMIN_GOOGLE", "chef@gmail.com")
    assert c.get("/api/admin/config").json() == {"google": True}
    etat = c.app.state
    import asyncio
    assert asyncio.run(etat.admin_google({"email": "intrus@gmail.com"})) == ""
    billet = asyncio.run(etat.admin_google({"email": "chef@gmail.com"}))
    assert c.post("/api/admin/google", json={"billet": billet}).json() == {"second_facteur": True}
    assert "jeton" in c.post("/api/admin/google", json={"billet": billet, "totp": secours[1]}).json()
    assert c.post("/api/admin/google", json={"billet": billet, "totp": secours[2]}).status_code == 401

    # Secours Render : le second facteur est suspendu
    monkeypatch.setenv("POLLENI_SECOND_FACTEUR", "desactive")
    billet = asyncio.run(etat.admin_google({"email": "chef@gmail.com"}))
    assert "jeton" in c.post("/api/admin/google", json={"billet": billet}).json()


def test_second_facteur_du_parent(monkeypatch):
    monkeypatch.setenv("POLLENI_IDENTITE_CLE", "cle-de-test-assez-longue")
    c = TestClient(creer_application(DepotMemoire()))
    corps = {"identifiant": "70000009", "preuve": "a" * 64}
    premier = c.post("/api/comptes", json={**corps, "accord_parent": True}).json()["jeton"]
    h = {"X-Jeton": c.post("/api/comptes/connexion", json=corps).json()["jeton"]}
    secret = c.post("/api/comptes/second-facteur/preparer", headers=h).json()["secret"]
    pas = int(time.time() // 30)
    secours = c.post("/api/comptes/second-facteur/activer", json={"code": totp.code(secret, pas)}, headers=h).json()["codes_de_secours"]
    # L'autre session (ouverte sans second facteur) est fermée ; le mot de passe seul ne suffit plus
    assert c.get("/api/comptes/moi", headers={"X-Jeton": premier}).status_code == 401
    assert c.post("/api/comptes/connexion", json=corps).json() == {"second_facteur": True}
    assert c.post("/api/comptes/connexion", json={**corps, "totp": totp.code(secret, pas)}).status_code == 401   # code déjà utilisé
    assert "jeton" in c.post("/api/comptes/connexion", json={**corps, "totp": secours[0]}).json()
    assert c.post("/api/comptes/connexion", json={**corps, "totp": secours[0]}).status_code == 401
    assert c.post("/api/comptes/second-facteur/desactiver", json={"code": secours[1]}, headers=h).status_code == 200
    assert "jeton" in c.post("/api/comptes/connexion", json=corps).json()
