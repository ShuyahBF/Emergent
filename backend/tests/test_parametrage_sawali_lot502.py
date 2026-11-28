"""Lot 502 — paramétrage des téléphones réservé au super-administrateur, côté SAWALI (propriétaire, 28/11/2026) :
profil « super_admin » (aucune restriction liée à l'appareil), zone déduite de l'APPLICATION + code client, réglages réseau décidés dans SAWALI.
Aucun accès réseau (Mongo simulé)."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "sawali_test_lot502")
os.environ.setdefault("JWT_SECRET", "secret-de-test")

import mongomock_motor
import pytest

import android_loois as al
import appareils_android as aa

SUPER = {"id": "u1", "role": "admin", "email": "admin@sawalismartsystems.com"}
ADMIN = {"id": "u2", "role": "admin", "email": "awa.badini@gmail.com"}


# ------------------------------------------------------------------------------------------------------------------ logique pure
def test_zone_deduite_de_l_application_et_du_code_client():
    assert aa.zone_depuis("biolog", "ipm") == "docx=IPM" and aa.zone_depuis("aizenta", "CMC") == "doc=CMC" and aa.zone_depuis("ekol", "") == "ekol"
    assert aa.zone_depuis("biolog", "") == "" and aa.zone_depuis("inconnue", "CMC") == "" and aa.zone_depuis("biolog", "a b") == ""
    assert [aa.application_de_la_zone(z) for z in ("docx=IPM", "doc=PMT", "ekol", "x")] == ["biolog", "aizenta", "ekol", ""]
    # La dernière ligne de la capture du propriétaire (« Biolog — CMC » avec base myAurora-IPM et client IPM) devient cohérente : zone docx=IPM
    z, err = aa.valider_zones_choix([{"application": "biolog", "base": "myAurora-IPM", "client_code": "IPM"},
                                     {"application": "ekol", "base": "e-KOL", "client_code": "EKOL"}])
    assert err == "" and [x["zone"] for x in z] == ["docx=IPM", "ekol"] and z[0]["base"] == "myAurora-IPM"
    assert aa.valider_zones_choix([{"application": "windev", "client_code": "CMC"}])[1] != ""
    ok, err = aa.valider_modifications({"application": "biolog", "client_code": "ipm", "base": "myAurora-IPM"})
    assert err == "" and ok["zone"] == "docx=IPM" and ok["client_code"] == "IPM"
    assert aa.valider_modifications({"application": "aizenta", "client_code": ""})[1] != ""                       # code client obligatoire
    assert aa.libelle_zone("doc=XYZ") == "Aizenta — XYZ"


def test_reglages_reseau_et_profil_super_admin():
    ok, err = aa.valider_modifications({"mode": "local", "url_locale": "http://192.168.100.254:4900/", "profil": "super_admin"})
    assert err == "" and ok == {"mode": "local", "url_locale": "http://192.168.100.254:4900", "urls_locales": ["http://192.168.100.254:4900"], "profil": "super_admin"}
    for mauvais in ({"mode": "wifi"}, {"url_locale": "http://41.138.1.2:8750"}, {"url_locale": "ftp://x"}, {"profil": "patron"}):
        assert aa.valider_modifications(mauvais)[1] != ""                                                          # adresse publique en http : refusée
    fiche = {"etat": "autorise", "zone": "docx=CMC", "base": "myAurora-CMC", "client_code": "CMC", "mode": "local", "url_locale": "http://192.168.1.10:8750",
             "zones_choix": [{"zone": "docx=PHL", "base": "myAurora", "client_code": "PHL"}]}
    assert aa.reponse_statut(fiche)["reglages"] == {"mode": "local", "url_locale": "http://192.168.1.10:8750", "urls_locales": ["http://192.168.1.10:8750"]}
    assert aa.reponse_statut(fiche)["zones"] == []                                                                  # profil agent : zone unique
    assert [z["zone"] for z in aa.reponse_statut({**fiche, "profil": "super_admin"})["zones"]] == ["docx=CMC", "docx=PHL"]
    assert aa.reponse_statut({**fiche, "etat": "interdit"})["reglages"] == {}
    esp = {"nom": "Biolog", "admin": "ADMIN", "caisse": True}
    assert al.droits(esp, "awa", "", False, False, profil="super_admin")["tableau_de_bord"] is True
    assert al.droits(esp, "awa", "", False, False, profil="agent")["tableau_de_bord"] is False


# ------------------------------------------------------------------------------------------------------------------ routes : seul le super-administrateur modifie
@pytest.fixture()
def client_http():
    from fastapi import APIRouter, FastAPI
    from fastapi.testclient import TestClient
    import routes.appareils_android as ra
    ra._limites.clear()
    db = mongomock_motor.AsyncMongoMockClient()["test_lot502"]
    etat = {"user": SUPER}
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def utilisateur():
        return etat["user"]
    ra.setup_appareils_android_routes(db=db, api=api, get_current_user=utilisateur)
    app.include_router(api)
    return TestClient(app), etat


def test_seul_le_super_administrateur_modifie_un_telephone(client_http):
    c, etat = client_http
    d = c.post("/api/android/appareil/enregistrer", json={"android_id": "ANDROID-ID-502502", "modele": "Xiaomi", "version_app": "1.10.0"}).json()
    aid = d["appareil_id"]
    etat["user"] = ADMIN
    liste = c.get("/api/admin/android-appareils").json()
    assert liste["peut_modifier"] is False and [a["cle"] for a in liste["applications"]] == ["biolog", "aizenta", "ekol"]
    assert c.put(f"/api/admin/android-appareils/{aid}", json={"etat": "autorise"}).status_code == 403
    assert c.post(f"/api/admin/android-appareils/{aid}/reinitialiser").status_code == 403
    assert c.delete(f"/api/admin/android-appareils/{aid}").status_code == 403
    assert c.post("/api/admin/android-appareils/nettoyer", json={}).status_code == 403
    etat["user"] = SUPER
    assert c.get("/api/admin/android-appareils").json()["peut_modifier"] is True
    m = c.put(f"/api/admin/android-appareils/{aid}", json={"etat": "autorise", "profil": "super_admin", "application": "biolog", "client_code": "IPM",
                                                          "base": "myAurora-IPM", "mode": "auto", "url_locale": "http://192.168.100.254:4900",
                                                          "zones_choix": [{"application": "aizenta", "base": "myAizenta-CMC", "client_code": "CMC"}]})
    assert m.status_code == 200 and m.json()["zone"] == "docx=IPM" and m.json()["zones_choix"][0]["zone"] == "doc=CMC"
    s = c.post("/api/android/appareil/statut", json={}, headers={"Authorization": f"Bearer {d['jeton']}"}).json()
    assert s["reglages"]["url_locale"] == "http://192.168.100.254:4900" and [z["zone"] for z in s["zones"]] == ["docx=IPM", "doc=CMC"]


# ------------------------------------------------------------------------------------------------------------------ lot 503
def test_doublons_adresses_locales_et_limite():
    # Même application, même base, même code client : ligne répétée ignorée ; même zone avec une autre base : conflit signalé avec les lignes
    z, err = aa.valider_zones_choix([{"application": "aizenta", "base": "myAizenta-CMC", "client_code": "CMC"},
                                     {"application": "aizenta", "base": "myAizenta-CMC", "client_code": "cmc"}])
    assert err == "" and len(z) == 1
    z, err = aa.valider_zones_choix([{"application": "aizenta", "base": "myAizenta-CMC", "client_code": "CMC"}, {"application": "biolog", "base": "myAurora", "client_code": "PHL"},
                                     {"application": "aizenta", "base": "myAizenta-AUTRE", "client_code": "CMC"}])
    assert z == [] and "lignes 1 et 3" in err
    assert aa.valider_zones_choix([{"application": "aizenta", "base": f"myAizenta-Z{i}", "client_code": f"Z{i}"} for i in range(12)])[1] == ""   # plus de 10 : accepté
    ok, err = aa.valider_modifications({"urls_locales": ["http://192.168.0.7:8750/", "http://192.168.0.104:8750", "", "http://192.168.0.7:8750"]})
    assert err == "" and ok == {"urls_locales": ["http://192.168.0.7:8750", "http://192.168.0.104:8750"], "url_locale": "http://192.168.0.7:8750"}
    assert aa.valider_modifications({"urls_locales": [f"http://192.168.0.{i}:8750" for i in range(6)]})[1] != ""                              # 6 adresses : refusé
    assert aa.valider_modifications({"url_locale": "http://192.168.1.10:8750"})[0]["urls_locales"] == ["http://192.168.1.10:8750"]          # ancienne forme
    r = aa.reponse_statut({"etat": "autorise", "zone": "docx=CMC", "urls_locales": ["http://192.168.0.7:8750", "http://10.0.0.2:8750"], "url_locale": "http://192.168.0.7:8750"})
    assert r["reglages"]["urls_locales"] == ["http://192.168.0.7:8750", "http://10.0.0.2:8750"]


def test_liste_partagee_entre_super_administrateurs(client_http):
    c, etat = client_http
    # Deux téléphones de super-administrateur
    a = c.post("/api/android/appareil/enregistrer", json={"android_id": "ANDROID-ID-503-AAA", "modele": "Xiaomi", "version_app": "1.11.0"}).json()
    b = c.post("/api/android/appareil/enregistrer", json={"android_id": "ANDROID-ID-503-BBB", "modele": "Samsung", "version_app": "1.11.0"}).json()
    for d in (a, b):
        c.put(f"/api/admin/android-appareils/{d['appareil_id']}", json={"etat": "autorise", "profil": "super_admin", "application": "biolog", "client_code": "IPM", "base": "myAurora-IPM"})
    # Premier affichage : liste proposée à partir des zones déjà saisies dans les fiches (lots 501-502)
    c.put(f"/api/admin/android-appareils/{a['appareil_id']}", json={"zones_choix": [{"application": "eKol", "base": "e-KOL", "client_code": "EKOL"}]})
    p = c.get("/api/admin/android-zones-partagees").json()
    assert p["enregistree"] is False and [z["zone"] for z in p["zones"]] == ["ekol"]
    etat["user"] = ADMIN
    assert c.put("/api/admin/android-zones-partagees", json={"zones": []}).status_code == 403                       # super-administrateur seulement
    etat["user"] = SUPER
    r = c.put("/api/admin/android-zones-partagees", json={"zones": [{"application": "aizenta", "base": "myAizenta-AMY", "client_code": "AMY"},
                                                                     {"application": "biolog", "base": "myAurora", "client_code": "PHL"}]})
    assert r.status_code == 200 and [z["zone"] for z in r.json()["zones"]] == ["doc=AMY", "docx=PHL"]
    assert c.get("/api/admin/android-appareils").json()["appareils"][0]["zones_choix"] == []                       # zones propres aux fiches reprises puis vidées
    for d in (a, b):                                                                                                 # les DEUX téléphones reçoivent la même liste
        s = c.post("/api/android/appareil/statut", json={}, headers={"Authorization": f"Bearer {d['jeton']}"}).json()
        assert [z["zone"] for z in s["zones"]] == ["docx=IPM", "doc=AMY", "docx=PHL"]
    s = c.post("/api/android/appareil/statut", json={}, headers={"Authorization": f"Bearer {a['jeton']}", "X-Zone": "doc=AMY"}).json()
    assert (s["zone"], s["base"], s["client_code"]) == ("doc=AMY", "myAizenta-AMY", "AMY")


def test_noms_courts_du_reseau_local_lot_503_2():
    """Lot 503.2 : un nom court de machine (IP en DHCP qui change) est accepté ; un nom de domaine en http:// ou une IP numérique restent refusés."""
    ok, err = aa.valider_modifications({"urls_locales": ["XERVEUR", "http://WENDSERVEUR:8750/", "wend-serveur:4900", "XERVEUR"]})
    assert err == "" and ok["urls_locales"] == ["http://XERVEUR", "http://WENDSERVEUR:8750", "http://wend-serveur:4900"]
    assert ok["url_locale"] == "http://XERVEUR"
    for mauvais in ("http://serveur.exemple.com", "http://3232235777", "http://41.138.1.2:8750", "SERVEUR:99999x", "ftp://SERVEUR", "http://bad name"):
        assert aa.valider_modifications({"urls_locales": [mauvais]})[1] != "", mauvais
    assert aa.valider_modifications({"urls_locales": ["https://serveur.exemple.com", "http://192.168.0.7:8750"]})[1] == ""      # formes d'avant inchangées
