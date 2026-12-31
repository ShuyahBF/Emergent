"""Lot 683 — historique à distance : numéros autorisés, commande WhatsApp, file servie au service Loois."""
import asyncio
from datetime import date

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import historique_distant as hd
from routes.historique_distant import setup_historique_distant_routes


def test_fiche_autorisee_toujours_limitee_a_des_cliniques():
    f = hd.nettoyer_autorise({"numero": "+226 00 00 00 11", "identite": "BADINI Awa", "clients": "phl, cmc", "expire": "2026-12-30"})
    assert f["clients"] == ["CMC", "PHL"] and f["avec_details"] is False
    assert hd.valide(f, date(2026, 12, 30)) and not hd.valide(f, date(2026, 12, 31)) and not hd.valide({**f, "actif": False}, date(2026, 12, 1))
    with pytest.raises(ValueError):
        hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": ""})


def test_commande_whatsapp():
    d = hd.analyser("Historique PHL 01/12/2026 30/12/2026 2 PDF sans détails")
    assert d == {"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30", "type": 2, "format": "pdf", "details": False}
    assert hd.analyser("historique PHL hier 30/12/2026") is None and hd.analyser("historique PHL 01/12/2026 30/12/2026 bientôt") is None


def test_numero_clinique_et_details_controles():
    async def scenario():
        db = AsyncMongoMockClient()["t683"]
        assert await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026") is None      # inconnu : silence
        await db["histo_autorises"].insert_one(hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"}))
        assert "pas autorisé" in await hd.traiter_whatsapp(db, "22600000011", "historique CMC 01/12/2026 30/12/2026")
        assert "détails ne sont pas permis" in await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026 avec détails")
        assert "Demande enregistrée" in await hd.traiter_whatsapp(db, "22600000011", "historique PHL 01/12/2026 30/12/2026 2 pdf")
        d = await db["histo_demandes"].find_one({})
        assert (d["client"], d["details"], d["etat"]) == ("PHL", False, "attente")
        assert await hd.traiter_whatsapp(db, "22600000011", "bonjour") is None
    asyncio.run(scenario())


def test_file_du_service_et_fichier():
    db = AsyncMongoMockClient()["t683b"]
    envois = []

    async def cle(_db, recue):
        return {"type": "client"} if recue == "CLE" else None

    async def media(to, kind, **kw):
        envois.append((to, kw["filename"], kw["public_url"]))
        return {"ok": True}

    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=cle, wa_send_media=media)
    app = FastAPI()
    app.include_router(api)
    with TestClient(app) as c:
        assert c.post("/api/admin/historique-distant/autorises", json={"numero": "00000011", "identite": "BADINI Awa"}).status_code == 422
        ident = c.post("/api/admin/historique-distant/demandes", json={"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30", "format": "pdf"}).json()["id"]
        poste = {"X-Loois-Cle": "CLE", "X-Loois-Poste": "XERVEUR", "X-Loois-Base": "PHL"}
        assert c.get("/api/loois-histo/poste/prochaine", headers={**poste, "X-Loois-Cle": "autre"}).status_code == 401
        assert c.get("/api/loois-histo/poste/prochaine", headers={**poste, "X-Loois-Base": "CMC"}).status_code == 204
        assert c.get("/api/loois-histo/poste/prochaine", headers=poste).json()["id"] == ident
        assert c.get("/api/loois-histo/poste/prochaine", headers=poste).status_code == 204
        assert c.post(f"/api/loois-histo/poste/resultat/{ident}", headers=poste, content=b"%PDF-1.4 essai").json() == {"ok": True}
        r = c.get(f"/api/admin/historique-distant/demandes/{ident}/fichier")
        assert r.content.startswith(b"%PDF") and "Historique_PHL_20261201_20261230_0.pdf" in r.headers["content-disposition"]
        assert c.get("/api/public/historique-distant/faux.9999999999.x").status_code == 404


def test_boutons_mobile_selon_le_numero_rattache():
    """Lot 684 : sans numéro (ou caissier) le téléphone garde sa fabrication ; la clinique et les détails viennent du serveur."""
    db = AsyncMongoMockClient()["t684"]
    seance = {"appareil": {"id": "a1", "client_code": "PHL"}, "d": {"caisse": True, "voir_tous_les_recus": True}}
    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    session_android=lambda: seance)
    app = FastAPI()
    app.include_router(api)
    corps = {"client": "CMC", "debut": "2026-12-01", "fin": "2026-12-30", "format": "excel", "details": True}
    with TestClient(app) as c:
        assert c.post("/api/android/historique", json=corps).json() == {"actif": False}
        seance["appareil"]["numero_historique"] = "00000011"
        assert c.post("/api/android/historique", json=corps).status_code == 403
        c.post("/api/admin/historique-distant/autorises", json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"})
        ident = c.post("/api/android/historique", json=corps).json()["id"]
        assert c.get(f"/api/android/historique/{ident}").json()["etat"] == "attente"
        d = asyncio.run(db["histo_demandes"].find_one({"id": ident}))
        assert (d["client"], d["details"], d["demandeur"]) == ("PHL", False, "android:a1")
        seance["d"]["voir_tous_les_recus"] = False
        assert c.post("/api/android/historique", json=corps).json() == {"actif": False}


def test_limite_par_jour_ecart_echec_et_remise_a_zero():
    """Lot 688 : 2 par jour et 6 h d'écart par défaut ; un échec ne compte pas ; la remise à zéro rouvre ; le refus est dit."""
    from datetime import datetime, timezone
    fiche = hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"})
    assert (fiche["par_jour"], fiche["ecart_h"]) == (2, 6)
    midi = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    faite = lambda h, etat="terminee": {"cree_le": midi.replace(hour=h).isoformat(), "etat": etat}
    assert hd.refus_quota([], fiche, midi) is None
    assert "espacées" in hd.refus_quota([faite(8)], fiche, midi) and "14:00" in hd.refus_quota([faite(8)], fiche, midi)
    assert hd.refus_quota([faite(6)], fiche, midi) is None and hd.refus_quota([faite(8, "echec")], fiche, midi) is None
    assert "limite atteinte" in hd.refus_quota([faite(0), faite(6)], fiche, midi)
    assert hd.refus_quota([faite(0), faite(6)], {**fiche, "raz_le": midi.replace(hour=7).isoformat()}, midi) is None
    with pytest.raises(ValueError):
        hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL", "par_jour": 0})

    async def scenario():
        db = AsyncMongoMockClient()["t688"]
        await db["histo_autorises"].insert_one(hd.nettoyer_autorise({"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"}))
        commande = "historique PHL 01/12/2026 30/12/2026"
        assert "Demande enregistrée" in await hd.traiter_whatsapp(db, "22600000011", commande)
        assert (await hd.traiter_whatsapp(db, "22600000011", commande)).startswith("Demande non acceptée")
        assert "mal écrite" in await hd.traiter_whatsapp(db, "22600000011", "historique PHL hier")
        await db["histo_autorises"].update_one({"cle": "00000011"}, {"$set": {"raz_le": hd.maintenant().isoformat()}})
        assert "Demande enregistrée" in await hd.traiter_whatsapp(db, "22600000011", commande)
        await db["histo_autorises"].update_one({"cle": "00000011"}, {"$set": {"actif": False}})
        assert "plus active" in await hd.traiter_whatsapp(db, "22600000011", commande)
    asyncio.run(scenario())


def test_mobile_refuse_au_dela_de_la_limite_et_previent_le_numero():
    db = AsyncMongoMockClient()["t688b"]
    textes = []

    async def texte(to, message, **_):
        textes.append((to, message))
        return {"ok": True}

    seance = {"appareil": {"id": "a1", "client_code": "PHL", "numero_historique": "00000011"}, "d": {"caisse": True, "voir_tous_les_recus": True}}
    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    session_android=lambda: seance, wa_send_text=texte)
    app = FastAPI()
    app.include_router(api)
    corps = {"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30", "format": "excel", "details": False}
    with TestClient(app) as c:
        c.post("/api/admin/historique-distant/autorises", json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL", "ecart_h": 0, "par_jour": 1})
        assert c.post("/api/android/historique", json=corps).status_code == 200
        r = c.post("/api/android/historique", json=corps)
        assert r.status_code == 429 and "limite atteinte" in r.json()["detail"]
        assert c.get("/api/admin/historique-distant/autorises").json()["autorises"][0]["utilisees"] == 1
        assert c.post("/api/admin/historique-distant/autorises/00000011/reinitialiser").status_code == 200
        assert c.post("/api/android/historique", json=corps).status_code == 200
    assert textes and textes[0][0] == "+00000011" and "non acceptée" in textes[0][1]


def test_lien_code_demande_et_telechargement(monkeypatch):
    """Lot 689 : lien personnel, code au numéro de la fiche, demande limitée aux cliniques, lien retiré = plus rien."""
    monkeypatch.setenv("JWT_SECRET", "secret-de-test-lot-689")
    db = AsyncMongoMockClient()["t689"]
    codes = []

    async def code(numero, valeur):
        codes.append((numero, valeur))
        return True

    async def texte(to, message, **_):
        return {"ok": True}

    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    envoyer_code=code, wa_send_text=texte)
    app = FastAPI()
    app.include_router(api)
    admin = "/api/admin/historique-distant/autorises"
    with TestClient(app) as c:
        c.post(admin, json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL", "expire": "2099-12-31"})
        assert c.post(f"{admin}/00000011/lien", json={"envoyer": True}).status_code == 200
        chemin = c.post(f"{admin}/00000011/lien", json={}).json()["lien"]
        assert chemin.startswith("/historique/") and "00000011" not in chemin
        assert c.post(f"{admin}/00000011/lien", json={}).json()["lien"] == chemin           # le même tant qu'il est valable
        base = f"/api/public/historique-lien/{chemin.split('/')[-1]}"
        assert c.get(base).status_code == 200 and c.get(base + "x").status_code == 404
        assert c.post(f"{base}/code", json={"telephone": "00000099"}).json() == {"ok": True}   # autre numéro : rien n'est envoyé
        assert c.post(f"{base}/code", json={"telephone": "00000011"}).json() == {"ok": True}
        for _ in range(50):              # le code part en arrière-plan : on laisse la tâche s'exécuter
            if codes:
                break
            c.get(base)
        assert len(codes) == 1 and codes[0][0].endswith("00000011")
        assert c.get(f"{base}/moi").status_code == 401
        assert c.post(f"{base}/verification", json={"telephone": "00000011", "code": "000000x"}).status_code == 401
        s = c.post(f"{base}/verification", json={"telephone": "00000011", "code": codes[0][1]}).json()["session"]
        h = {"X-Historique-Session": s}
        demande = {"client": "PHL", "debut": "2026-12-01", "fin": "2026-12-30"}
        assert c.post(f"{base}/demandes", headers=h, json={**demande, "client": "CMC"}).status_code == 403
        assert c.post(f"{base}/demandes", headers=h, json={**demande, "details": True}).status_code == 403
        ident = c.post(f"{base}/demandes", headers=h, json=demande).json()["id"]
        moi = c.get(f"{base}/moi", headers=h).json()
        assert moi["utilisees"] == 1 and moi["demandes"][0]["id"] == ident and moi["blocage"]
        assert c.get(f"{base}/demandes/{ident}/fichier", headers=h).status_code == 404         # pas encore produit
        assert c.get("/api/admin/historique-distant/journal").json()["lignes"]
        assert c.delete(f"{admin}/00000011/lien").status_code == 200
        assert c.get(f"{base}/moi", headers=h).status_code == 404
        c.post(admin, json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL", "expire": "2020-01-01"})
        assert c.post(f"{admin}/00000011/lien", json={}).status_code == 409                 # autorisation expirée : refus clair


def test_lien_et_code_partent_par_modele(monkeypatch):
    """Lot 690 : avec un modèle réglé, jamais de texte libre ; sans modèle et hors 24 h, refus expliqué."""
    monkeypatch.setenv("JWT_SECRET", "secret-de-test-lot-690")
    db = AsyncMongoMockClient()["t690"]
    modeles, textes = [], []

    async def modele(to, nom, langue, composants):
        modeles.append([p["text"] for p in composants[0]["parameters"]])
        return {"ok": True}

    async def texte(to, message, **_):
        textes.append(message)
        return {"ok": True}

    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    wa_send_text=texte, wa_send_template=modele)
    app = FastAPI()
    app.include_router(api)
    admin = "/api/admin/historique-distant/autorises"

    def attendre(c, condition):
        for _ in range(50):
            if condition():
                return
            c.get(admin)

    with TestClient(app) as c:
        c.post(admin, json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"})
        c.post(f"{admin}/00000011/lien", json={"envoyer": True})
        attendre(c, lambda: c.get(admin).json()["autorises"][0].get("lien_envoi"))
        envoi = c.get(admin).json()["autorises"][0]["lien_envoi"]
        assert envoi["ok"] is False and "modèle" in envoi["erreur"] and not textes
        asyncio.run(db.settings.insert_one({"_id": "global", "liluvine_transmission_modele": "modele_essai"}))
        chemin = c.post(f"{admin}/00000011/lien", json={"envoyer": True}).json()["lien"]
        attendre(c, lambda: modeles)
        assert chemin in modeles[0][2] and not textes
        base = f"/api/public/historique-lien/{chemin.split('/')[-1]}"
        c.post(f"{base}/code", json={"telephone": "00000011"})
        attendre(c, lambda: len(modeles) == 2)
        assert "Votre code est" in modeles[1][2] and not textes


def test_suivi_et_blocages_des_liens(monkeypatch):
    """Lot 691 : envoi suivi avec son état de remise ; numéro ou adresse bloqués = lien refusé, puis rétabli au déblocage."""
    monkeypatch.setenv("JWT_SECRET", "secret-de-test-lot-691")
    db = AsyncMongoMockClient()["t691"]

    async def modele(to, nom, langue, composants):
        return {"ok": True, "message_id": "wamid.essai"}

    async def texte(to, message, **_):
        return {"ok": True}

    api = APIRouter(prefix="/api")
    setup_historique_distant_routes(db=db, api=api, get_current_user=lambda: {"id": "u", "role": "admin"}, identifier_cle=None,
                                    wa_send_text=texte, wa_send_template=modele)
    app = FastAPI()
    app.include_router(api)
    admin = "/api/admin/historique-distant"

    with TestClient(app) as c:
        asyncio.run(db.settings.insert_one({"_id": "global", "liluvine_transmission_modele": "modele_essai"}))
        c.post(f"{admin}/autorises", json={"numero": "00000011", "identite": "BADINI Awa", "clients": "PHL"})
        chemin = c.post(f"{admin}/autorises/00000011/lien", json={"envoyer": True}).json()["lien"]
        for _ in range(50):
            envois = c.get(f"{admin}/messages").json()["messages"]
            if envois:
                break
        assert envois[0]["etat"] == "accepte" and envois[0]["nom_declare"] == "BADINI Awa"
        asyncio.run(db.wa_pending_statuses.insert_one({"message_id": "wamid.essai", "wa_status": "read"}))
        assert c.get(f"{admin}/messages").json()["messages"][0]["etat"] == "lu"

        public = f"/api/public/historique-lien/{chemin.split('/')[-1]}"
        for nature, valeur in (("numero", "00000011"), ("ip", "testclient")):
            assert c.post(f"{admin}/blocages", json={"nature": nature, "valeur": valeur}).status_code == 200
            assert c.get(public).status_code == 403
            if nature == "numero":
                assert c.post(f"{admin}/autorises/00000011/lien", json={"envoyer": True}).status_code == 409
                assert asyncio.run(hd.autorise_du_numero(db, "00000011")) is None
            bid = c.get(f"{admin}/blocages").json()["blocages"][0]["id"]
            assert c.delete(f"{admin}/blocages/{bid}").status_code == 200
            assert c.get(public).status_code == 200
        refus = c.get(f"{admin}/journal", params={"evenement": "refus_bloque"}).json()["lignes"]
        assert len(refus) == 2 and refus[0]["nom_declare"] == "BADINI Awa"
        assert c.get(f"{admin}/journal", params={"du": "2000-01-01", "au": "2000-01-02"}).json()["lignes"] == []
