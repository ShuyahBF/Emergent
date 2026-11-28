"""Lot 501 — choix de la zone au lancement de Loois Mobile (demande du propriétaire, super-administrateur, 28/11/2026).
L'administrateur liste les zones permises dans la fiche du téléphone ; l'APK envoie la zone choisie (en-tête X-Zone) ; SAWALI la vérifie à chaque appel.
Aucun accès réseau (Mongo simulé)."""
import asyncio
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "sawali_test_lot501")
os.environ.setdefault("JWT_SECRET", "secret-de-test")

import mongomock_motor
import pytest

import appareils_android as aa
import serveurs_locaux as sl

FICHE = {"id": "a1", "etat": "autorise", "profil": "super_admin", "zone": "docx=CMC", "base": "myAurora-CMC", "client_code": "CMC",
         "zones_choix": [{"zone": "docx=PHL", "base": "myAurora", "client_code": "PHL"}, {"zone": "doc=CMC", "base": "myAizenta-CMC", "client_code": "CMC"}]}


# ------------------------------------------------------------------------------------------------------------------ logique pure
def test_validation_des_zones_au_choix():
    z, err = aa.valider_zones_choix([{"zone": "docx=PHL", "client_code": "phl"}, {"zone": ""}, {"zone": "doc=PMT", "base": "myAizenta-PMT", "client_code": "PMT"}])
    assert err == "" and z == [{"zone": "docx=PHL", "base": "myAurora", "client_code": "PHL"}, {"zone": "doc=PMT", "base": "myAizenta-PMT", "client_code": "PMT"}]
    assert aa.valider_zones_choix(None) == ([], "") and aa.valider_zones_choix([]) == ([], "")
    for mauvais in ("docx=PHL", [{"zone": "docx=PHL; DROP", "client_code": "PHL"}], [{"zone": "docx=PHL"}],          # pas une liste, zone invalide, client manquant
                    [{"zone": "docx=XYZ", "client_code": "XYZ"}],                                                      # zone hors liste sans base
                    [{"zone": "docx=PHL", "client_code": "PHL"}, {"zone": "docx=PHL", "base": "autre", "client_code": "PHL"}],   # même zone, autre base (lot 503)
                    [{"zone": f"doc=Z{i}", "base": "b", "client_code": f"Z{i}"} for i in range(51)]):                 # trop de zones (50 au maximum, lot 503)
        assert aa.valider_zones_choix(mauvais)[1] != ""
    ok, err = aa.valider_modifications({"zones_choix": [{"zone": "ekol", "client_code": "ekol"}]})
    assert err == "" and ok == {"zones_choix": [{"zone": "ekol", "base": "e-KOL", "client_code": "EKOL"}]}


def test_zones_permises_et_zone_effective():
    assert aa.zones_permises({"zone": "docx=CMC", "zones_choix": []}) == []                                        # pas de choix : comme avant
    z = aa.zones_permises(FICHE)
    assert [x["zone"] for x in z] == ["docx=CMC", "docx=PHL", "doc=CMC"] and z[1]["libelle"] == "Biolog — PHL (sans suffixe)"
    f, ok = aa.zone_effective(FICHE, "docx=PHL")
    assert ok and (f["zone"], f["base"], f["client_code"]) == ("docx=PHL", "myAurora", "PHL") and FICHE["zone"] == "docx=CMC"   # fiche d'origine intacte
    assert aa.zone_effective(FICHE, None) == (FICHE, True) and aa.zone_effective(FICHE, "docx=CMC") == (FICHE, True)
    assert aa.zone_effective(FICHE, "doc=PMT") == (FICHE, False)                                                   # zone non permise
    assert aa.zone_effective({**FICHE, "zones_choix": []}, "docx=PHL")[1] is False                                 # appareil à zone unique
    r = aa.reponse_statut(FICHE)
    assert [x["zone"] for x in r["zones"]] == ["docx=CMC", "docx=PHL", "doc=CMC"] and "client_code" not in r["zones"][0]
    assert aa.reponse_statut({**FICHE, "etat": "interdit"})["zones"] == []                                         # appareil interdit : rien


def test_session_liee_a_la_zone():
    jeton = sl.creer_session("s" * 32, "a1", "AWA", "G", {}, zone="docx=PHL")
    assert sl.lire_session("s" * 32, jeton)["zone"] == "docx=PHL"
    assert "zone" not in sl.lire_session("s" * 32, sl.creer_session("s" * 32, "a1", "AWA", "G", {}))               # ancienne forme inchangée


# ------------------------------------------------------------------------------------------------------------------ routes
@pytest.fixture()
def client_http():
    from fastapi import APIRouter, FastAPI
    from fastapi.testclient import TestClient
    import routes.appareils_android as ra
    ra._limites.clear()
    db = mongomock_motor.AsyncMongoMockClient()["test_lot501"]
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def utilisateur():
        return {"id": "u1", "role": "admin", "email": "admin@sawalismartsystems.com"}
    ra.setup_appareils_android_routes(db=db, api=api, get_current_user=utilisateur)
    app.include_router(api)
    return TestClient(app), db


def test_statut_avec_choix_de_zone(client_http):
    c, db = client_http
    d = c.post("/api/android/appareil/enregistrer", json={"android_id": "ANDROID-ID-501501", "modele": "Pixel", "version_app": "1.9.0"}).json()
    jeton, aid = d["jeton"], d["appareil_id"]
    m = c.put(f"/api/admin/android-appareils/{aid}", json={"etat": "autorise", "profil": "super_admin", "zone": "docx=CMC", "base": "myAurora-CMC", "client_code": "CMC",
                                                          "zones_choix": [{"zone": "docx=PHL", "client_code": "PHL"}]})
    assert m.status_code == 200 and m.json()["zones_choix"] == [{"zone": "docx=PHL", "base": "myAurora", "client_code": "PHL"}]
    h = {"Authorization": f"Bearer {jeton}"}
    s = c.post("/api/android/appareil/statut", json={}, headers=h).json()
    assert s["zone"] == "docx=CMC" and [z["zone"] for z in s["zones"]] == ["docx=CMC", "docx=PHL"] and s["zone_refusee"] is False
    s = c.post("/api/android/appareil/statut", json={}, headers={**h, "X-Zone": "docx=PHL"}).json()
    assert (s["zone"], s["base"], s["client_code"]) == ("docx=PHL", "myAurora", "PHL")
    s = c.post("/api/android/appareil/statut", json={}, headers={**h, "X-Zone": "doc=PMT"}).json()
    assert s["zone"] == "docx=CMC" and s["zone_refusee"] is True                                                    # zone non permise : zone principale
    fiche = asyncio.new_event_loop().run_until_complete(aa.lire_un(db, aid))
    assert fiche["zone"] == "docx=CMC"                                                                              # la fiche n'est jamais réécrite
    m = c.put(f"/api/admin/android-appareils/{aid}", json={"zones_choix": [{"zone": "docx=PHL"}]})
    assert m.status_code == 422                                                                                     # code client manquant


def test_connexion_dans_la_zone_choisie_et_session_liee_a_la_zone():
    from tests.test_android_loois_lot475 import construire_banc, entetes
    c, b = construire_banc()
    asyncio.new_event_loop().run_until_complete(aa.modifier(b["db"], b["fiche"]["id"], {"profil": "super_admin", "zones_choix": [{"zone": "docx=IPM", "base": "myAurora-IPM", "client_code": "CMC"}]}))
    h = {**entetes(b), "X-Zone": "docx=IPM"}          # le banc simule une base Biolog ; même machine cliente (CMC) pour la zone au choix
    r = c.post("/api/android/connexion", json={"login": "tassembh", "mot_de_passe": "secret123"}, headers=h)
    assert r.status_code == 200 and r.json()["appareil"] == {"zone": "docx=IPM", "base": "myAurora-IPM", "client": "CMC"}
    session = r.json()["session"]
    assert c.get("/api/android/moi", headers={**h, "X-Session": session}).json()["appareil"]["zone"] == "docx=IPM"
    m = c.get("/api/android/moi", headers=entetes(b, session))                                                      # même session, zone principale
    assert m.status_code == 401 and "autre zone" in m.json()["detail"]
    assert c.post("/api/android/connexion", json={"login": "tassembh", "mot_de_passe": "secret123"}, headers={**entetes(b), "X-Zone": "doc=PMT"}).status_code == 403
