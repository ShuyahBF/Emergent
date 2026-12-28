"""Le suivi n'existe qu'avec l'accord du parent, et chacun peut l'arrêter."""
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application

POINT = {"quand": 1, "donnees": "A" * 40}


def test_accord_obligatoire_puis_arret():
    c = TestClient(creer_application(DepotMemoire()))
    s = c.post("/api/suivis").json()
    url, enfant = f"/api/suivis/{s['id']}", {"X-Jeton": s["jeton"]}
    # Sans accord du parent : rien n'est reçu
    assert c.post(url + "/positions", json={"points": [POINT]}, headers=enfant).status_code == 403
    assert c.post(url + "/accepter", json={"invitation": "x" * 20, "nom": "BADINI Awa", "accord": True}).status_code == 404
    assert c.post(url + "/accepter", json={"invitation": s["invitation"], "nom": "BADINI Awa", "accord": False}).status_code == 422
    parent = {"X-Jeton": c.post(url + "/accepter", json={"invitation": s["invitation"], "nom": "BADINI Awa", "accord": True}).json()["jeton"]}
    # Le lien ne sert qu'une fois
    assert c.post(url + "/accepter", json={"invitation": s["invitation"], "nom": "Autre", "accord": True}).status_code == 409
    assert c.post(url + "/positions", json={"points": [POINT]}, headers=enfant).status_code == 200
    assert c.get(url, headers=parent).json()["points"] == [POINT]
    assert "points" not in c.get(url, headers=enfant).json()
    assert c.get(url, headers={"X-Jeton": "faux"}).status_code == 404
    assert c.delete(url, headers=enfant).status_code == 200
    assert c.get(url, headers=parent).status_code == 404


def test_page_parent_et_sante(monkeypatch):
    monkeypatch.delenv("POLLENI_MONGO_URL", raising=False)
    c = TestClient(creer_application())
    assert "Accepter Le Suivi" in c.get("/suivre").text
    assert c.get("/api/sante").json() == {"ok": True, "base": False, "ip": "testclient"}
    assert c.post("/api/suivis").status_code == 503


def test_invitation_par_liluvine_signee_et_limitee(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-d-essai")
    recus = []

    def sawali(requete):
        brut = requete.content.decode()
        attendu = hmac.new(b"cle-d-essai", f"{requete.headers['X-Timestamp']}.{brut}".encode(), hashlib.sha256).hexdigest()
        assert requete.headers["X-Signature"] == attendu and requete.headers["X-Emetteur"] == "polleni"
        recus.append(json.loads(brut))
        return httpx.Response(200, json={"ok": True})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(sawali)))
    s = c.post("/api/suivis").json()
    url, jeton = f"/api/suivis/{s['id']}/inviter", {"X-Jeton": s["jeton"]}
    demande = {"telephone": "70 00 00 00", "nom": "BADINI Awa", "invitation": s["invitation"], "cle": "k" * 43}
    assert c.post(url, json={**demande, "nom": "voir www.site.com"}, headers=jeton).status_code == 422
    assert c.post(url, json={**demande, "nom": "http://x"}, headers=jeton).status_code == 422
    assert c.post(url, json={**demande, "telephone": "123456789"}, headers=jeton).status_code == 422
    assert c.post(url, json=demande, headers=jeton).status_code == 200
    assert recus[0]["to"] == "+22670000000"
    assert f"/suivre#{s['id']}.{s['invitation']}." in recus[0]["invitation"]["lien"]
    assert c.post(url, json=demande, headers={"X-Jeton": "faux"}).status_code == 404
    assert c.post(url, json=demande, headers=jeton).status_code == 200
    assert c.post(url, json=demande, headers=jeton).status_code == 200   # la 3e : encore permise
    assert c.post(url, json=demande, headers=jeton).status_code == 429


def test_publicites_relayees(monkeypatch):
    appels = []

    def sawali(requete):
        appels.append(str(requete.url))
        if requete.url.path.endswith("/liste"):
            return httpx.Response(200, json={"banners": [{"id": "a1", "image_url": "/api/files/9", "target_url": "https://exemple.bf",
                                                           "advertiser_name": "Librairie"}]})
        return httpx.Response(200, json={"ok": True})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(sawali)))
    annonces = c.get("/api/publicites").json()["annonces"]
    assert annonces[0]["image"] == "https://api.sawalismartsystems.com/api/files/9"
    assert c.post("/api/publicites/a1/clic").json()["url"] == "https://exemple.bf"
    assert c.post("/api/publicites/inconnue/clic").status_code == 404
    assert "placement=polleni" in appels[0]


def test_accord_par_le_bouton_whatsapp(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-d-essai")
    c = TestClient(creer_application(DepotMemoire()))
    s = c.post("/api/suivis").json()
    url = f"/api/suivis/{s['id']}"
    assert c.post(url + "/ouvrir", json={"invitation": s["invitation"]}).status_code == 409     # pas encore accepté

    def retour(choix, cle="cle-d-essai"):
        brut = json.dumps({"type": "invitation", "id": f"polleni-{s['id']}-1", "de": "+22670001234", "choix": choix})
        ts = str(int(time.time()))
        return c.post("/api/webhooks/liluvine-retour", content=brut, headers={
            "X-Timestamp": ts, "X-Signature": hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()})

    jeton = {"X-Jeton": s["jeton"]}
    assert retour("accepter", cle="autre").status_code == 401
    assert retour("plus_tard").status_code == 200
    assert c.get(url, headers=jeton).json() == {"accepte_par": None, "reponse": "plus_tard", "remise": ""}
    assert retour("accepter").status_code == 200
    assert c.get(url, headers=jeton).json()["accepte_par"] == "votre parent (WhatsApp …1234)"
    parent = c.post(url + "/ouvrir", json={"invitation": s["invitation"]}).json()["jeton"]
    assert c.get(url, headers={"X-Jeton": parent}).json()["points"] == []
    assert c.post(url + "/ouvrir", json={"invitation": s["invitation"]}).status_code == 409     # une seule fois


# L'élève voit qu'une invitation n'a pas été remise ; un accusé en retard d'un envoi précédent ne compte pas
def test_invitation_non_remise(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-d-essai")
    c = TestClient(creer_application(DepotMemoire(), transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))))
    s = c.post("/api/suivis").json()
    url, enfant = f"/api/suivis/{s['id']}", {"X-Jeton": s["jeton"]}
    envoi = {"telephone": "70000000", "nom": "BADINI Awa", "invitation": s["invitation"], "cle": "A" * 43}

    def retour(rang, statut):
        brut = json.dumps({"type": "statut", "id": f"polleni-{s['id']}-{rang}", "statut": statut}).encode()
        ts = str(int(time.time()))
        sig = hmac.new(b"cle-d-essai", ts.encode() + b"." + brut, hashlib.sha256).hexdigest()
        assert c.post("/api/webhooks/liluvine-retour", content=brut, headers={"X-Timestamp": ts, "X-Signature": sig}).status_code == 200

    assert c.post(url + "/inviter", json=envoi, headers=enfant).status_code == 200
    retour(1, "failed")
    assert c.get(url, headers=enfant).json()["remise"] == "non_remise"
    assert c.post(url + "/inviter", json=envoi, headers=enfant).status_code == 200
    assert c.get(url, headers=enfant).json()["remise"] == ""
    retour(1, "failed")
    assert c.get(url, headers=enfant).json()["remise"] == ""
    retour(2, "delivered")
    assert c.get(url, headers=enfant).json()["remise"] == "remise"


def test_carte_servie_par_nous():
    c = TestClient(creer_application(DepotMemoire()))
    page = c.get("/suivre").text
    assert "carte/leaflet.js" in page and "unpkg" not in page and "cdn" not in page.lower()
    assert c.get("/carte/leaflet.js").status_code == 200 and "text/css" in c.get("/carte/leaflet.css").headers["content-type"]
    assert c.get("/carte/serveur.py").status_code == 404
