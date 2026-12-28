"""Essai puis blocage, quotas selon la formule, bulletin des parents, classes."""
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def application(monkeypatch, etat):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    depot = DepotMemoire()

    def sawali(r):
        if r.url.path.endswith("/droits"):
            return httpx.Response(200, json={"niveau": etat["niveau"], "blocage": True, "essai_jours": 10, "expire_le": None})
        return httpx.Response(200, json={"questions": [{"question": f"Q{i}", "attendu": ""} for i in range(10)]})

    return TestClient(creer_application(depot, httpx.MockTransport(sawali))), depot


def compte(c, numero):
    return {"X-Jeton": c.post("/api/comptes", json={"identifiant": numero, "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}


def test_essai_blocage_et_quotas(monkeypatch):
    etat = {"niveau": ""}
    c, depot = application(monkeypatch, etat)
    q = "/api/droits?appareil=" + "a" * 32 + "&empreinte=" + "e" * 32
    d = c.get(q).json()
    assert d["niveau"] == "essai" and not d["bloque"] and (d["periode"], d["quota"]) == ("semaine", 10)
    demande = {"appareil": "a" * 32, "empreinte": "e" * 32, "matiere": "SVT", "nombre": 10, "textes": "La cellule est l'unité de base de tous les êtres vivants."}
    assert c.post("/api/eval/questions", json=demande).json()["reste"] == 0
    assert c.post("/api/eval/questions", json=demande).status_code == 429
    # Essai vieux de 11 jours : bloqué, même avec une autre installation du même téléphone ou un nouveau compte
    depot.essais["appareil:" + "e" * 32] = datetime.now(timezone.utc) - timedelta(days=11)
    autre = "/api/droits?appareil=" + "b" * 32 + "&empreinte=" + "e" * 32
    assert c.get(autre).json()["bloque"]
    h = compte(c, "70000001")
    assert c.get(autre, headers=h).json()["bloque"]
    assert c.post("/api/eval/questions", json=demande).status_code == 402
    etat["niveau"] = "platinium"
    d = c.get(autre, headers=h).json()
    assert not d["bloque"] and (d["periode"], d["quota"]) == ("mois", 60)
    monkeypatch.setenv("POLLENI_COMPTES_LIBRES", "22670000001")
    etat["niveau"] = ""
    assert c.get(autre, headers=h).json()["niveau"] == "libre"


def test_bulletin_des_parents(monkeypatch):
    c, _ = application(monkeypatch, {"niveau": ""})
    b = c.post("/api/bulletins").json()
    assert c.get(f"/api/bulletins/{b['id']}").status_code == 404                     # rien encore
    assert c.put(f"/api/bulletins/{b['id']}", json={"donnees": "x" * 40}, headers={"X-Jeton": "faux"}).status_code == 404
    assert c.put(f"/api/bulletins/{b['id']}", json={"donnees": "x" * 40}, headers={"X-Jeton": b["jeton"]}).status_code == 200
    assert c.get(f"/api/bulletins/{b['id']}").json()["donnees"] == "x" * 40
    assert c.post(f"/api/suivis/{b['id']}/accepter", json={"invitation": "z" * 20, "accord": True, "nom": "X Y"}).status_code in (404, 422)
    assert c.delete(f"/api/bulletins/{b['id']}", headers={"X-Jeton": b["jeton"]}).status_code == 200
    assert c.get("/bulletin").status_code == 200


def test_classes(monkeypatch):
    c, _ = application(monkeypatch, {"niveau": ""})
    a, b, z = compte(c, "70000001"), compte(c, "70000002"), compte(c, "70000003")
    k = c.post("/api/classes", json={"nom": "Terminale D", "pseudo": "Awa"}, headers=a).json()
    assert c.get(f"/api/classes/{k['id']}", headers=b).status_code == 404            # pas membre : rien
    assert c.post("/api/classes/rejoindre", json={"code": "ZZZZZZZZ", "pseudo": "Ali"}, headers=b).status_code == 404
    assert c.post("/api/classes/rejoindre", json={"code": k["code"].lower(), "pseudo": "Ali"}, headers=b).status_code == 200
    assert c.post(f"/api/classes/{k['id']}/renommer", json={"nom": "Tle D"}, headers=b).status_code == 403
    assert c.post(f"/api/classes/{k['id']}/renommer", json={"nom": "Tle D"}, headers=a).status_code == 200
    e = c.post(f"/api/classes/{k['id']}/elements", json={"type": "evaluation", "titre": "SVT", "contenu": "{\"q\":1}"}, headers=a).json()["id"]
    c.post(f"/api/classes/{k['id']}/elements", json={"type": "message", "contenu": "Bonjour"}, headers=b)
    assert c.post(f"/api/classes/{k['id']}/elements/{e}/score", json={"note": 7.5}, headers=b).status_code == 200
    vue = c.get(f"/api/classes/{k['id']}", headers=b).json()
    assert vue["nom"] == "Tle D" and [x["type"] for x in vue["elements"]] == ["evaluation", "message"]
    assert vue["elements"][0]["scores"] == [{"nom": "Ali", "note": 7.5}] and "compte" not in str(vue["membres"]) and "7000000" not in str(vue)
    assert c.delete(f"/api/classes/{k['id']}/elements/{e}", headers=b).status_code == 403
    c.post(f"/api/classes/{k['id']}/quitter", headers=a)                              # l'autre membre devient administrateur
    assert c.get(f"/api/classes/{k['id']}", headers=b).json()["admin"] is True
    assert c.get("/api/classes", headers=a).json()["classes"] == [] and c.get("/api/classes", headers=z).json()["classes"] == []
    c.post(f"/api/classes/{k['id']}/quitter", headers=b)
    assert c.get(f"/api/classes/{k['id']}", headers=b).status_code == 404


def test_photos_du_suivi(monkeypatch):
    c, _ = application(monkeypatch, {"niveau": ""})
    b = c.post("/api/bulletins").json()
    url, h = f"/api/bulletins/{b['id']}/photos/page-1.jpg", {"X-Jeton": b["jeton"]}
    assert c.put(url, json={"contenu": "x" * 40, "compte": "faux-jeton-compte"}, headers=h).status_code == 401      # compte en ligne exigé
    jeton = compte(c, "70000009")["X-Jeton"]
    assert c.put(url, json={"contenu": "x" * 40, "compte": jeton}, headers={"X-Jeton": "faux"}).status_code == 404
    assert c.put(url, json={"contenu": "x" * 40, "compte": jeton}, headers=h).status_code == 200
    assert c.get(f"/api/bulletins/{b['id']}/photos").json()["photos"] == ["page-1.jpg"]
    assert c.get(url).json()["contenu"] == "x" * 40
    assert c.delete(f"/api/bulletins/{b['id']}", headers=h).status_code == 200
    assert c.get(url).status_code == 404
    assert c.get("/suivre-app").status_code == 200


def test_apports_du_parent(monkeypatch):
    import hashlib
    c, _ = application(monkeypatch, {"niveau": ""})
    b = c.post("/api/bulletins").json()
    url, enfant = f"/api/bulletins/{b['id']}/retour", {"X-Jeton": b["jeton"]}
    parent = "p" * 64
    assert c.post(url, json={"donnees": "x" * 40}, headers={"X-Jeton": parent}).status_code == 404     # droit pas encore ouvert
    c.put(f"/api/bulletins/{b['id']}", json={"donnees": "d" * 40, "retour": hashlib.sha256(parent.encode()).hexdigest()}, headers=enfant)
    assert c.post(url, json={"donnees": "x" * 40}, headers={"X-Jeton": "q" * 64}).status_code == 404
    assert c.post(url, json={"donnees": "x" * 40}, headers={"X-Jeton": parent}).json()["n"] == 1
    assert c.post(url, json={"donnees": "y" * 40}, headers={"X-Jeton": parent}).json()["n"] == 2
    assert c.get(url, headers={"X-Jeton": parent}).status_code == 404                               # seul l'enfant lit
    assert [r["n"] for r in c.get(url, headers=enfant).json()["retours"]] == [1, 2]
    c.delete(url + "?jusqua=1", headers=enfant)
    assert [r["n"] for r in c.get(url, headers=enfant).json()["retours"]] == [2]


def test_suivi_gratuit_couvert_par_l_enfant(monkeypatch):
    import hashlib
    etat = {"niveau": ""}
    c, depot = application(monkeypatch, etat)
    b = c.post("/api/bulletins").json()
    parent, enfant = "p" * 64, {"appareil": "c" * 32, "empreinte": "d" * 32}
    c.put(f"/api/bulletins/{b['id']}", json={"donnees": "d" * 40, "retour": hashlib.sha256(parent.encode()).hexdigest(), "qui": enfant},
          headers={"X-Jeton": b["jeton"]})
    url, h = f"/api/bulletins/{b['id']}/droits", {"X-Jeton": parent}
    assert c.get(url, headers={"X-Jeton": "faux"}).status_code == 404
    assert c.get(url, headers=h).json()["niveau"] == "essai"
    # Le parent, dont l'essai est fini, prépare des questions dans l'espace : elles comptent sur le quota de l'enfant
    depot.essais["appareil:" + "e" * 32] = datetime.now(timezone.utc) - timedelta(days=30)
    demande = {"appareil": "a" * 32, "empreinte": "e" * 32, "matiere": "SVT", "nombre": 10, "textes": "La cellule est l'unité de base de tous les êtres vivants."}
    assert c.post("/api/eval/questions", json=demande).status_code == 402
    assert c.post("/api/eval/questions", json={**demande, "suivi": b["id"], "retour": "faux"}).status_code == 404
    assert c.post("/api/eval/questions", json={**demande, "suivi": b["id"], "retour": parent}).status_code == 200
    assert c.get(url, headers=h).json()["restant"] == 0
    # Enfant sans essai ni abonnement : son espace se ferme aussi (un compte bloqué ne contourne rien en se suivant lui-même)
    depot.essais["appareil:" + "d" * 32] = datetime.now(timezone.utc) - timedelta(days=30)
    assert c.get(url, headers=h).json()["bloque"]
    assert c.post("/api/eval/questions", json={**demande, "suivi": b["id"], "retour": parent}).status_code == 402


def test_espace_de_classe(monkeypatch):
    c, _ = application(monkeypatch, {"niveau": ""})
    a, b, z = compte(c, "awa.badini@gmail.com"), compte(c, "eleve@gmail.com"), compte(c, "autre@gmail.com")
    k = c.post("/api/classes", json={"nom": "Terminale D", "pseudo": "Awa"}, headers=a).json()
    c.post("/api/classes/rejoindre", json={"code": k["code"], "pseudo": "Ali"}, headers=b)
    c.post("/api/classes/rejoindre", json={"code": k["code"], "pseudo": "Zoe"}, headers=z)
    url = f"/api/classes/{k['id']}"
    contenu = '{"profil":{},"tables":{"Matiere":[]}}'
    assert c.put(url + "/contenu", json={"contenu": contenu}, headers=b).status_code == 403      # un inscrit ne publie pas
    assert c.put(url + "/contenu", json={"contenu": "pas du json"}, headers=a).status_code == 422
    assert c.put(url + "/contenu", json={"contenu": contenu}, headers=a).status_code == 200
    r = c.get(url + "/contenu", headers=b).json()
    assert r["contenu"] == contenu
    assert c.get(url + "/contenu", params={"depuis": r["maj"]}, headers=b).json()["contenu"] == ""
    assert c.put(url + "/progression", json={"progression": [{"matiere": "SVT", "derniere": 8}]}, headers=b).status_code == 200
    vus = lambda h: {m["nom"]: "progres" in m for m in c.get(url, headers=h).json()["membres"]}
    assert vus(a)["Ali"] and vus(b)["Ali"] and not vus(z)["Ali"]      # le créateur et l'intéressé seulement
    assert c.get("/classe").status_code == 200
