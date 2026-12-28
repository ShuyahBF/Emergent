import base64

from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application

PHOTO = base64.b64encode(b"\xff\xd8\xff\xe0photo").decode()


def _compte(c, numero):
    return {"X-Jeton": c.post("/api/comptes", json={"identifiant": numero, "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}


def test_tele_reliee_une_fois_puis_revisions():
    depot = DepotMemoire()
    c = TestClient(creer_application(depot))
    moi, autre = _compte(c, "70000051"), _compte(c, "70000052")
    tv = c.post("/api/tv").json()
    cote_tele, racine = {"X-Jeton": tv["jeton"]}, f"/api/tv/{tv['id']}"
    assert len(tv["code"]) == 6 and c.get("/tv").status_code == 200
    assert c.post("/api/tv/appairer", json={"code": tv["code"]}).status_code == 401                 # compte exigé
    assert c.post("/api/tv/appairer", headers=moi, json={"code": tv["code"]}).json() == {"id": tv["id"], "code": tv["code"]}
    assert c.get("/api/tv/mienne", headers=moi).json()["code"] == tv["code"]                        # gardée dans le compte

    dossier = {"dossier": {"cours": [{"id": 1, "texte": "Le cycle de l'eau"}]}, "images": ["p1"]}
    assert c.put(f"{racine}/dossier", headers=autre, json=dossier).status_code == 404               # pas reliée à ce compte
    assert c.put(f"{racine}/dossier", headers=moi, json=dossier).json()["manquantes"] == ["p1"]
    assert c.put(f"{racine}/image/p1", headers=moi, json={"image": "aGVsbG8="}).status_code == 422
    assert c.put(f"{racine}/image/p1", headers=moi, json={"image": PHOTO}).status_code == 200
    assert c.put(f"{racine}/dossier", headers=moi, json=dossier).json()["manquantes"] == []
    assert c.get(f"{racine}/dossier", headers=moi).status_code == 404                               # secret propre à la télé

    # Redémarrage du serveur : code, liaison et révisions sont toujours là, téléphone éteint
    c2 = TestClient(creer_application(depot))
    etat = c2.get(racine, headers=cote_tele).json()
    assert etat["code"] == tv["code"] and etat["appaire"] and etat["version"] > 0
    assert c2.get(f"{racine}/dossier", headers=cote_tele).json()["dossier"]["cours"][0]["texte"] == "Le cycle de l'eau"
    assert c2.get(f"{racine}/image/p1", headers=cote_tele).json()["image"] == PHOTO
    assert c2.put(f"{racine}/dossier", headers=moi, json=dossier).json()["allumee"] is True

    # « Oublier » efface les révisions ; le code reste à cette télé et n'est pas redonné
    assert c2.delete(racine, headers=moi).status_code == 200
    assert c2.get(f"{racine}/dossier", headers=cote_tele).json()["dossier"] is None
    assert c2.get(f"{racine}/image/p1", headers=cote_tele).status_code == 404
    assert c2.post("/api/tv").json()["code"] != tv["code"]
    assert c2.get(racine, headers=cote_tele).json()["code"] == tv["code"]


def test_la_tele_recopie_le_telephone_seulement_si_elle_le_demande():
    c = TestClient(creer_application(DepotMemoire()))
    moi, autre = _compte(c, "70000061"), _compte(c, "70000062")
    tv = c.post("/api/tv").json()
    cote_tele, racine = {"X-Jeton": tv["jeton"]}, f"/api/tv/{tv['id']}"
    c.post("/api/tv/appairer", headers=moi, json={"code": tv["code"]})
    vue = {"titre": "Mes Cours", "cartes": [{"titre": "Sciences", "lignes": ["2 pages"]}]}
    # Sans la case cochée, rien n'est gardé
    assert c.put(f"{racine}/vue", headers=moi, json=vue).json()["suivre"] is False
    # Le téléphone ne peut pas cocher la case à la place de la télé
    assert c.put(f"{racine}/suivre", headers=moi, json={"suivre": True}).status_code == 403
    assert c.put(f"{racine}/suivre", headers=cote_tele, json={"suivre": True}).status_code == 200
    assert c.get("/api/tv/mienne", headers=moi).json()["suivre"] is True
    assert c.put(f"{racine}/vue", headers=autre, json=vue).status_code == 404
    assert c.put(f"{racine}/vue", headers=moi, json={"image": "aGVsbG8="}).status_code == 422
    assert c.put(f"{racine}/vue", headers=moi, json=vue).json()["suivre"] is True
    assert c.get(racine, headers=cote_tele).json()["vue_version"] > 0
    assert c.get(f"{racine}/vue", headers=cote_tele).json()["vue"]["titre"] == "Mes Cours"
    # « Arrêter » sur le téléphone : la case se décoche et l'écran disparaît
    assert c.put(f"{racine}/suivre", headers=autre, json={"suivre": False}).status_code == 404
    assert c.put(f"{racine}/suivre", headers=moi, json={"suivre": False}).status_code == 200
    assert c.get(racine, headers=cote_tele).json()["suivre"] is False
    assert c.get(f"{racine}/vue", headers=cote_tele).json()["vue"] is None
