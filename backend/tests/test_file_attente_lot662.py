# Lot 662 — écran de file d'attente : règles pures, liaison d'une télé par code, appel d'un ticket, vie privée.
import asyncio

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import file_attente as fa
from routes.file_attente import setup_file_attente_routes


def test_reglages_nettoyes_et_bornes():
    r = fa.nettoyer_reglages({"nom": "  Salle   A ", "source": "video", "adresse": "https://exemple.org/flux.m3u8", "duree_liste": 2, "duree_actualites": 99999})
    assert r["nom"] == "Salle A" and r["duree_liste"] == fa.DUREE_MIN and r["duree_actualites"] == fa.DUREE_MAX and r["son"] is False
    assert fa.nettoyer_reglages({"nom": "A", "source": "aucune", "adresse": "https://exemple.org/x"})["adresse"] == ""     # sans source, l'adresse n'est pas gardée
    for faux in ({"nom": ""}, {"nom": "A", "source": "radio"}, {"nom": "A", "source": "page", "adresse": "http://exemple.org"},
                 {"nom": "A", "source": "video", "adresse": "javascript:alert(1)"}, {"nom": "A", "source": "page", "adresse": "https://exemple.org/a b"}):
        with pytest.raises(ValueError):
            fa.nettoyer_reglages(faux)


def test_numero_court_et_etats():
    assert fa.numero_court("#LLV-SAWALI-202603") == "03" and fa.numero_court("#LLV-CMC-2026104") == "104" and fa.numero_court("A-12") == "A-12"
    assert fa.etat_ticket({}) == "attente" and fa.etat_ticket({"appele_le": "2026-12-29T09:00:00"}) == "appele"
    assert fa.etat_ticket({"appele_le": "x", "rappele": True}) == "termine"
    assert fa.code_propre("123 456") == "123456" and fa.guichet_propre("  Caisse   2 \n") == "Caisse 2"


def test_vue_de_la_tele_sans_donnee_personnelle():
    tickets = [{"numero": "#LLV-SAWALI-202603", "donne_le": "2026-12-29T08:00:00", "telephone": "22670000001"},
               {"numero": "#LLV-SAWALI-202607", "donne_le": "2026-12-29T08:05:00", "appele_le": "2026-12-29T09:00:00", "guichet": "2", "telephone": "22670000002"},
               {"numero": "#LLV-SAWALI-202609", "donne_le": "2026-12-29T08:06:00", "appele_le": "2026-12-29T09:10:00", "guichet": "1"},
               {"numero": "#LLV-SAWALI-202612", "donne_le": "2026-12-29T08:01:00", "rappele": True, "appele_le": "2026-12-29T08:30:00"}]
    v = fa.vue_tele(tickets)
    assert [a["court"] for a in v["appels"]] == ["09", "07"]            # le plus récemment appelé d'abord ; un ticket terminé n'est plus montré
    assert [a["court"] for a in v["attente"]] == ["03"] and v["nb_attente"] == 1
    assert "2267" not in str(v) and "telephone" not in str(v)            # jamais de numéro de téléphone


def test_limite_d_essais():
    journal = [0.0, 10.0, 20.0]
    assert fa.limite_atteinte(journal, 30.0, 3, 900) is True
    assert fa.limite_atteinte(journal, 915.0, 3, 900) is False and journal == [20.0]     # les essais anciens sont oubliés


def _application():
    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"id": "u1", "role": "admin", "email": "a@b.c", "full_name": "Admin Essai"}
    setup_file_attente_routes(db=db, api=api, get_current_user=lambda: utilisateur)
    app.include_router(api)
    return db, app, utilisateur


def test_liaison_par_code_appel_et_droits():
    db, app, utilisateur = _application()
    asyncio.new_event_loop().run_until_complete(db.users.insert_one({"id": "c1", "role": "client", "company": "Clinique Essai", "client_code": "CMC"}))
    with TestClient(app) as c:
        page = c.get("/api/file-attente/tv")
        assert page.status_code == 200 and "__EMPREINTE_PAGE__" not in page.text and "Écran de file d'attente" in page.text
        tele = c.post("/api/file-attente/tv/nouveau").json()
        etat = f"/api/file-attente/tv/{tele['id']}/etat"
        secret = {"X-Tele-Secret": tele["secret"]}
        assert c.get(etat).status_code == 404 and c.get(etat, headers={"X-Tele-Secret": "faux"}).status_code == 404      # sans le secret : rien
        assert c.get(etat, headers=secret).json()["code"] == tele["code"]
        # liaison : code faux refusé, bon code accepté une seule fois
        assert c.post("/api/admin/file-attente/ecrans/relier", json={"code": "000000" if tele["code"] != "000000" else "111111"}).status_code == 404
        assert c.post("/api/admin/file-attente/ecrans/relier", json={"code": tele["code"], "nom": "Accueil"}).status_code == 200
        assert c.post("/api/admin/file-attente/ecrans/relier", json={"code": tele["code"]}).status_code == 404
        liste = c.get("/api/admin/file-attente/ecrans").json()
        e = liste["ecrans"][0]
        assert e["nom"] == "Accueil" and e["en_ligne"] is True and "secret" not in e and "code" not in e and liste["clients"] == [{"id": "c1", "nom": "Clinique Essai"}]
        # réglages : adresse non sûre refusée, client inconnu refusé, bons réglages lus par la télé
        base = f"/api/admin/file-attente/ecrans/{e['id']}"
        assert c.put(base, json={"nom": "Accueil", "source": "video", "adresse": "http://x.y/z.mp4"}).status_code == 422
        assert c.put(base, json={"nom": "Accueil", "client_id": "inconnu"}).status_code == 422
        assert c.put(base, json={"nom": "Accueil", "client_id": "c1", "source": "video", "adresse": "https://exemple.org/a.mp4", "message": "Bienvenue"}).status_code == 200
        # tickets : un au guichet pour le client, un pour SAWALI (pas montré sur cet écran)
        t = c.post("/api/admin/file-attente/tickets", json={"client_id": "c1"}).json()["ticket"]
        assert t["numero"].startswith("#LLV-CMC-") and t["canal"] == "guichet" and t["telephone"] == ""
        c.post("/api/admin/file-attente/tickets", json={})
        vu = c.get(etat, headers=secret).json()
        assert vu["relie"] and vu["nb_attente"] == 1 and vu["appels"] == [] and vu["reglages"]["message"] == "Bienvenue" and "client_id" not in vu["reglages"]
        assert c.post(f"/api/admin/liluvine-tickets/{t['id']}/appeler", json={"guichet": " Caisse  2 "}).status_code == 200
        vu = c.get(etat, headers=secret).json()
        assert vu["nb_attente"] == 0 and vu["appels"][0]["guichet"] == "Caisse 2" and vu["appels"][0]["numero"] == t["numero"]
        assert c.post(f"/api/admin/liluvine-tickets/{t['id']}/appeler", json={"appele": False}).status_code == 200
        assert c.get(etat, headers=secret).json()["nb_attente"] == 1
        assert c.post("/api/admin/liluvine-tickets/inconnu/appeler", json={}).status_code == 404
        # droits : un client ne règle ni n'appelle ; un superviseur appelle mais ne règle pas les écrans
        utilisateur["role"] = "client"
        assert c.get("/api/admin/file-attente/ecrans").status_code == 403 and c.post("/api/admin/file-attente/tickets", json={}).status_code == 403
        utilisateur["role"] = "superviseur"
        assert c.get("/api/admin/file-attente/ecrans").status_code == 403 and c.post("/api/admin/file-attente/tickets", json={}).status_code == 200
        utilisateur["role"] = "admin"
        # écran retiré : la télé reçoit 404 et s'annoncera de nouveau
        assert c.delete(base).status_code == 200 and c.get(etat, headers=secret).status_code == 404
