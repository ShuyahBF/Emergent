"""Identité et droit d'accès : CNIB pour l'adulte, justificatif pour l'apprenant, super-administrateur, interrupteur des règles."""
import base64
import io
import json
import re
from datetime import date, timedelta

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from pollen_i.depot import DepotMemoire
from pollen_i.identite import decider
from pollen_i.serveur import creer_application


def photo():
    b = io.BytesIO()
    Image.new("RGB", (800, 600), (30, 120, 60)).save(b, format="JPEG")
    return base64.b64encode(b.getvalue()).decode()


CNIB = {"type_document": "cnib", "lisible": True, "capture_ecran_ou_photocopie": False, "indices_falsification": False, "nom": "BADINI",
        "prenoms": "Awa", "date_naissance": "1985-03-02", "date_expiration": "2999-01-01", "numero": "B12345678"}
CARTE = {"type_document": "carte_scolaire", "lisible": True, "entete_etablissement": True, "etablissement": "Lycée X", "nom": "BADINI", "prenoms": "Ali"}


def test_decisions():
    j = date(2026, 1, 1)
    assert decider("cnib", CNIB, "BADINI Awa", j)["statut"] == "verifiee"
    assert decider("cnib", CNIB, "BADINI Awa", j)["niveau"] == "adulte"
    assert decider("cnib", {**CNIB, "date_naissance": "2010-01-01"}, "BADINI Awa", j)["niveau"] == "apprenant"
    assert decider("cnib", {**CNIB, "date_expiration": "2020-01-01"}, "BADINI Awa", j)["statut"] == "rejetee"
    assert decider("cnib", CNIB, "OUEDRAOGO Paul", j)["statut"] == "a_verifier"
    assert decider("cnib", None, "BADINI Awa", j)["statut"] == "a_verifier"
    assert decider("justificatif", CARTE, "BADINI Ali", j)["statut"] == "a_verifier"          # jamais validé tout seul
    assert decider("justificatif", {**CARTE, "entete_etablissement": False}, "BADINI Ali", j)["statut"] == "rejetee"


def test_parcours_complet(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    monkeypatch.setenv("POLLENI_IDENTITE_CLE", "une-cle-de-test-assez-longue")
    monkeypatch.setenv("POLLENI_SUPER_ADMIN", "70000009")
    monkeypatch.setenv("POLLENI_ANTHROPIC_API_KEY", "x")
    etat = {"lecture": CNIB, "niveau": "basique", "code": ""}

    def dehors(r):
        if r.url.host == "api.anthropic.com":
            return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(etat["lecture"])}]})
        if r.url.path.endswith("/liluvine-send"):
            etat["code"] = re.search(r"\d{6}", json.loads(r.content)["message"]).group(0)
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json={"niveau": etat["niveau"], "blocage": True, "essai_jours": 10, "expire_le": None})

    depot = DepotMemoire()
    c = TestClient(creer_application(depot, httpx.MockTransport(dehors)))

    def compte(numero):
        return {"X-Jeton": c.post("/api/comptes", json={"identifiant": numero, "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}

    parent, enfant = compte("70000001"), compte("70000002")
    b = c.post("/api/bulletins").json()
    qui = {"appareil": "a" * 32, "empreinte": "e" * 32, "compte": enfant["X-Jeton"]}
    publier = lambda: c.put(f"/api/bulletins/{b['id']}", json={"donnees": "x" * 40, "qui": qui}, headers={"X-Jeton": b["jeton"]})
    lire = lambda: c.get(f"/api/bulletins/{b['id']}", headers={"X-Compte": parent["X-Jeton"]})
    # Règles éteintes : rien ne change
    assert publier().status_code == 200 and c.get(f"/api/bulletins/{b['id']}").status_code == 200

    # Connexion du super-administrateur par code ; un mauvais code est refusé
    assert c.get("/api/admin/comptes").status_code == 401
    assert c.post("/api/admin/code").status_code == 200
    assert c.post("/api/admin/connexion", json={"code": "abcdef"}).status_code == 401
    jeton = c.post("/api/admin/connexion", json={"code": etat["code"]}).json()["jeton"]
    assert c.post("/api/admin/connexion", json={"code": etat["code"]}).status_code == 401     # usage unique
    a = {"X-Admin": jeton}
    assert c.put("/api/admin/reglages", json={"regles": True}, headers=a).status_code == 200

    assert publier().status_code == 403                                   # l'enfant n'a pas de pièce
    assert c.get(f"/api/bulletins/{b['id']}").status_code == 403          # lecteur anonyme
    assert c.post("/api/classes", json={"nom": "Tle D", "pseudo": "Awa"}, headers=parent).status_code == 403

    # Le parent : CNIB validée tout de suite, sans photo gardée
    assert c.post("/api/identite", json={"type": "cnib", "nom": "BADINI Awa", "image": photo()}, headers=parent).json()["statut"] == "verifiee"
    assert c.post("/api/classes", json={"nom": "Tle D", "pseudo": "Awa"}, headers=parent).status_code == 201
    assert not any(v for (_, n), v in depot.blocs.items() if n == "identite")

    # L'enfant : justificatif, en attente, validé par le super-administrateur
    etat["lecture"] = CARTE
    assert c.post("/api/identite", json={"type": "justificatif", "nom": "BADINI Ali", "image": photo()}, headers=enfant).json()["statut"] == "a_verifier"
    liste = c.get("/api/admin/comptes", headers=a).json()["comptes"]
    cible = next(x for x in liste if x["identifiant"].endswith("70000002"))
    assert c.get(f"/api/admin/comptes/{cible['id']}/photo", headers=a).status_code == 200
    assert c.post(f"/api/admin/comptes/{cible['id']}/decision", json={"action": "valider", "niveau": "adulte"}, headers=a).status_code == 200
    assert c.get("/api/acces", headers=enfant).json()["niveau"] == "apprenant"                 # un justificatif ne fait pas un adulte
    assert c.get(f"/api/admin/comptes/{cible['id']}/photo", headers=a).status_code == 404     # photo effacée
    assert publier().status_code == 200 and lire().status_code == 200
    assert c.post("/api/classes", json={"nom": "Gang", "pseudo": "Ali"}, headers=enfant).status_code == 403

    # Sans abonnement : bloqué, sauf dispense
    etat["niveau"] = ""
    moi = next(x for x in liste if x["identifiant"].endswith("70000001"))
    c.post(f"/api/admin/comptes/{moi['id']}/decision", json={"action": "exiger_abonnement"}, headers=a)   # vide le cache
    assert lire().status_code == 403
    c.post(f"/api/admin/comptes/{moi['id']}/decision", json={"action": "dispenser"}, headers=a)
    assert lire().status_code == 200
    # Retrait par l'administrateur, et le mot de passe reste intact
    c.post(f"/api/admin/comptes/{moi['id']}/decision", json={"action": "refuser", "motif": "doute"}, headers=a)
    assert lire().status_code == 403
    assert c.post("/api/comptes/connexion", json={"identifiant": "70000001", "preuve": "a" * 64}).status_code == 200
    assert c.get("/api/admin/journal", headers=a).json()["journal"] and c.get("/admin").status_code == 200


def test_pispi_et_diagnostic(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    monkeypatch.delenv("POLLENI_IDENTITE_CLE", raising=False)
    monkeypatch.setenv("POLLENI_SUPER_ADMIN", "abc")
    vus = []

    def sawali(r):
        vus.append(r.url.path)
        return httpx.Response(200, json={"reference": "ABO-1234ABCD", "statut": "pispi_verification", "bloc": {}})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(sawali)))
    d = c.post("/api/admin/code").json()["detail"]
    assert "POLLENI_IDENTITE_CLE absente" in d and "POLLENI_SUPER_ADMIN n'est pas un numéro valide" in d and "abc" not in d
    assert c.post("/api/abonnement/pispi/demander", json={"formule_id": "f1"}).status_code == 401
    h = {"X-Jeton": c.post("/api/comptes", json={"identifiant": "70000001", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}
    assert c.post("/api/abonnement/pispi/demander", json={"formule_id": "f1"}, headers=h).status_code == 200
    assert c.post("/api/abonnement/pispi/declarer", json={"reference": "ABO-1234ABCD", "reference_bancaire": "VIR-9"}, headers=h).status_code == 200
    assert vus[-2:] == ["/api/formules-plateformes/pispi/demander", "/api/formules-plateformes/pispi/declarer"]
    assert "PI-SPI" in c.get("/bulletin").text


def test_compte_google_du_super_admin_toujours_admis(monkeypatch):
    import asyncio
    monkeypatch.setenv("POLLENI_SUPER_ADMIN_GOOGLE", "chef@gmail.com")
    depot = DepotMemoire()
    asyncio.run(depot.ecrire_reglages({"regles": True}))
    c = TestClient(creer_application(depot))
    h = {"X-Jeton": c.post("/api/comptes", json={"identifiant": "70000021", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}
    assert c.get("/api/acces", headers=h).json()["acces"] is False          # ni pièce, ni lien Google : bloqué
    compte = asyncio.run(depot.chercher_compte("identifiant", "22670000021"))
    compte["google"] = {"sub": "1", "email": "chef@gmail.com"}
    asyncio.run(depot.ecrire_compte(compte))
    a = c.get("/api/acces", headers=h).json()
    assert a["acces"] is True and a["niveau"] == "adulte"


def test_compte_de_test_jamais_bloque(monkeypatch):
    import asyncio
    monkeypatch.setenv("POLLENI_COMPTES_LIBRES", "70 00 00 31, pas-un-compte,")   # 8 chiffres, comme on les écrit ; une erreur de saisie est ignorée
    depot = DepotMemoire()
    asyncio.run(depot.ecrire_reglages({"regles": True}))
    c = TestClient(creer_application(depot))
    h = {"X-Jeton": c.post("/api/comptes", json={"identifiant": "70000031", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}
    a = c.get("/api/acces", headers=h).json()
    assert a["acces"] is True and a["niveau"] == "adulte" and a["super_admin"] is False   # testeur, pas super-admin


def test_bulletin_parents_reconnait_la_session_de_l_en_tete(monkeypatch):
    import asyncio
    monkeypatch.setenv("POLLENI_COMPTES_LIBRES", "22670000041")
    depot = DepotMemoire()
    asyncio.run(depot.ecrire_reglages({"regles": True}))
    c = TestClient(creer_application(depot))
    session = c.post("/api/comptes", json={"identifiant": "70000041", "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]
    b = c.post("/api/bulletins").json()
    envoi = lambda h: c.put(f"/api/bulletins/{b['id']}", headers={"X-Jeton": b["jeton"], **h}, json={"donnees": "A" * 40})
    assert envoi({}).status_code == 403                                   # sans session : toujours refusé
    assert envoi({"X-Compte": session}).status_code == 200
