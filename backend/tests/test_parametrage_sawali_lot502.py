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
    assert err == "" and ok == {"mode": "local", "url_locale": "http://192.168.100.254:4900", "profil": "super_admin"}
    for mauvais in ({"mode": "wifi"}, {"url_locale": "http://41.138.1.2:8750"}, {"url_locale": "ftp://x"}, {"profil": "patron"}):
        assert aa.valider_modifications(mauvais)[1] != ""                                                          # adresse publique en http : refusée
    fiche = {"etat": "autorise", "zone": "docx=CMC", "base": "myAurora-CMC", "client_code": "CMC", "mode": "local", "url_locale": "http://192.168.1.10:8750",
             "zones_choix": [{"zone": "docx=PHL", "base": "myAurora", "client_code": "PHL"}]}
    assert aa.reponse_statut(fiche)["reglages"] == {"mode": "local", "url_locale": "http://192.168.1.10:8750"}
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
