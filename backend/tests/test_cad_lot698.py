"""Lot 698 — abonnés au contrôle à distance : rattachement d'un appareil, limite de postes, prise en main et retrait."""
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from routes.cad import setup_cad_routes
from tests.test_controle_distance_lot131 import TECH, _app, _run

import cad as R

ADMIN = {"id": "adm", "role": "admin", "email": "a@x"}


def _cad(base):
    codes = []

    async def envoyer(numero, code):
        codes.append((numero, code))
        return True

    async def utilisateur():
        return ADMIN

    api = APIRouter(prefix="/api")
    setup_cad_routes(db=base, api=api, get_current_user=utilisateur, envoyer_code=envoyer)
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), codes


def _compte(c, postes=1, telephone="70 00 00 00"):
    r = c.post("/api/admin/cad/comptes", json={"nom": "Clinique Essai", "telephone": telephone, "formule": "pro",
                                               "postes_max": postes, "echeance": "2099-12-31"})
    assert r.status_code == 200, r.text
    return r.json()


def _rattacher(c, codes, base, empreinte="a" * 32):
    _run(base.cad_codes.delete_many({}))          # oublie le délai d'une minute entre deux envois
    assert c.post("/api/cad/streamer/code", json={"telephone": "70000000"}).status_code == 200
    return c.post("/api/cad/streamer/rattacher", json={"telephone": "70000000", "code": codes[-1][1], "empreinte": empreinte, "nom": "Tablette\nAccueil"})


def test_numero_et_compte():
    assert R.numero("70 00 00 00") == "22670000000" and R.numero("12") == ""


def test_rattachement_limite_et_retrait():
    client, base = _app()
    c, codes = _cad(base)
    _compte(c)
    # numéro inconnu : même réponse, aucun code envoyé
    assert c.post("/api/cad/streamer/code", json={"telephone": "71000000"}).status_code == 200 and not codes
    r = _rattacher(c, codes, base)
    assert r.status_code == 200, r.text
    jeton, appareil = r.json()["jeton"], r.json()["appareil_id"]
    assert c.get("/api/cad/streamer/etat", headers={"x-cad-appareil": jeton}).json()["nom"] == "Tablette Accueil"
    assert _rattacher(c, codes, base, "b" * 32).status_code == 409          # 1 seul appareil permis
    assert c.post("/api/cad/streamer/rattacher", json={"telephone": "70000000", "code": "000000", "empreinte": "a" * 32}).status_code == 401

    # l'appareil apparaît dans la liste du technicien, reçoit la demande et l'accepte
    entetes = {"x-cad-appareil": jeton}
    assert client.get("/api/controle-distance/poste/demande?poste_id=autre", headers=entetes).json()["demande"] is None
    postes = client.get("/api/controle-distance/postes", headers=TECH).json()["postes"]
    assert [p["id"] for p in postes if p.get("type_poste") == "android"] == [f"cad-{appareil}"]
    sid = client.post("/api/controle-distance/sessions", json={"poste_id": f"cad-{appareil}", "mode": "controler"}, headers=TECH).json()["session_id"]
    assert client.get("/api/controle-distance/poste/demande", headers=entetes).json()["demande"]["session_id"] == sid
    ok = client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True, "mode": "voir"}, headers=entetes)
    assert ok.status_code == 200 and ok.json()["mode"] == "voir" and ok.json()["jeton"]

    # retiré : le jeton ne vaut plus rien et le poste disparaît
    assert c.delete(f"/api/admin/cad/appareils/{appareil}").status_code == 200
    assert client.get("/api/controle-distance/poste/demande", headers=entetes).status_code == 401
    assert not _run(base.support_loois_postes.find({"type_poste": "android"}).to_list(None))


def test_abonnement_revoque():
    client, base = _app()
    c, codes = _cad(base)
    compte = _compte(c, postes=3)
    jeton = _rattacher(c, codes, base).json()["jeton"]
    c.put(f"/api/admin/cad/comptes/{compte['id']}", json={"statut": "revoquee"})
    assert client.get("/api/controle-distance/poste/demande", headers={"x-cad-appareil": jeton}).status_code == 401


def test_l_abonne_pilote_seulement_ses_appareils():
    client, base = _app()
    c, codes = _cad(base)
    _compte(c, postes=2)
    jeton_appareil = _rattacher(c, codes, base).json()["jeton"]
    entetes = {"x-cad-appareil": jeton_appareil}
    client.get("/api/controle-distance/poste/demande", headers=entetes)
    # accès de pilotage : un code distinct, puis un jeton
    assert c.post("/api/cad/pilote/code", json={"telephone": "70000000"}).status_code == 200
    jeton = c.post("/api/cad/pilote/entrer", json={"telephone": "70000000", "code": codes[-1][1]}).json()["jeton"]
    p = {"x-cad-pilote": jeton}
    assert client.get("/api/cad/pilote/appareils").status_code == 401
    liste = client.get("/api/cad/pilote/appareils", headers=p).json()["appareils"]
    assert len(liste) == 1 and liste[0]["en_ligne"]
    base_url = "/api/cad/pilote/controle-distance"
    assert client.post(f"{base_url}/sessions", json={"poste_id": "loois-autre", "mode": "voir"}, headers=p).status_code == 404
    # Lot 701 : dossier de base de SON appareil enregistré et relu ; l'appareil d'un autre est introuvable
    dossiers = f"{base_url}/postes/{liste[0]['poste_id']}/dossiers"
    assert client.put(dossiers, json={"dossier_base": "Dossier partagé"}, headers=p).status_code == 200
    assert client.get(dossiers, headers=p).json()["dossier_base"] == "Dossier partagé"
    assert client.put(f"{base_url}/postes/loois-autre/dossiers", json={"dossier_base": "x"}, headers=p).status_code == 404
    sid = client.post(f"{base_url}/sessions", json={"poste_id": liste[0]["poste_id"], "mode": "controler"}, headers=p).json()["session_id"]
    demande = client.get("/api/controle-distance/poste/demande", headers=entetes).json()["demande"]
    assert demande["session_id"] == sid and demande["enregistree"] is False
    client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True}, headers=entetes)
    assert client.get(f"{base_url}/sessions/{sid}", headers=p).json()["jeton"]
    assert client.post(f"{base_url}/sessions/{sid}/arreter", headers=p).status_code == 200
    assert _run(base.controle_distance_sessions.find_one({"id": sid}))["client_id"] is None
    # Lot 716 : l'abonné retire lui-même son appareil (un inconnu est introuvable, sans accès : refusé)
    mien = liste[0]["poste_id"].replace("cad-", "")
    assert c.delete(f"/api/cad/pilote/appareils/{mien}").status_code == 401
    assert c.delete("/api/cad/pilote/appareils/autre", headers=p).status_code == 404
    assert c.delete(f"/api/cad/pilote/appareils/{mien}", headers=p).status_code == 200
    assert client.get("/api/cad/pilote/appareils", headers=p).json()["appareils"] == []
    assert client.get("/api/controle-distance/poste/demande", headers=entetes).status_code == 401


def test_journal_d_activite():
    client, base = _app()
    c, codes = _cad(base)
    compte = _compte(c)
    for i, abonne in enumerate((True, False)):
        _run(base.controle_distance_sessions.insert_one({
            "id": f"s{i}", "numero": f"CD-{i}", "cle_client_code": f"CAD-{compte['id']}", "poste_nom": "Tablette",
            "par_abonne": abonne, "technicien_nom": "Awa", "mode": "controler", "statut": "terminee", "duree_s": 90,
            "motif_fin": "arrêtée par le technicien", "cree_le": f"2027-01-0{i + 1}T10:00:00+00:00",
            "actions": [{"type": "fichier_envoye", "detail": "secret.pdf (1 o)"}]}))
    # une prise en main d'un poste Loois n'apparaît pas
    _run(base.controle_distance_sessions.insert_one({"id": "x", "cle_client_code": "PHL", "cree_le": "2027-01-01T00:00:00+00:00"}))
    url = "/api/admin/cad/journal?du=2027-01-01&au=2027-01-02"
    lignes = c.get(url).json()["lignes"]
    assert [x["numero"] for x in lignes] == ["CD-1", "CD-0"] and lignes[1]["par"] == "Abonné"
    assert lignes[1]["motif_fin"] == "arrêtée par l'abonné" and lignes[0]["par"] == "Awa"
    assert lignes[0]["fichiers_envoyes"] == 1 and "secret" not in str(lignes) and lignes[0]["compte"] == "Clinique Essai"
    assert c.get("/api/admin/cad/journal?du=hier").status_code == 422
    # abonné : sans jeton, refus ; avec jeton, ses seules séances
    assert c.get("/api/cad/pilote/journal").status_code == 401
    assert c.post("/api/cad/pilote/code", json={"telephone": "70000000"}).status_code == 200
    jeton = c.post("/api/cad/pilote/entrer", json={"telephone": "70000000", "code": codes[-1][1]}).json()["jeton"]
    mien = c.get("/api/cad/pilote/journal?du=2027-01-01&au=2027-01-02", headers={"x-cad-pilote": jeton}).json()
    assert len(mien["lignes"]) == 2


def test_commandes_lot703():
    from routes import controle_distance as cd
    assert cd.message_poste_autorise({"type": "message"}, "voir") and cd.message_poste_autorise({"type": "applications_liste"})
    assert "message" in cd.COMMANDES_AFFICHAGE and "application_ouvrir" in cd.COMMANDES_ENTREE
    assert cd.action_journal({"type": "application_ouvrir", "paquet": "a.b"}) == {"type": "application_ouverte", "detail": "a.b"}
    assert cd.action_journal({"type": "message", "texte": "bonjour"}) is None


def test_poste_memorise_et_code_d_ajout():
    client, base = _app()
    c, codes = _cad(base)
    compte = _compte(c, postes=2)

    def entrer(memoriser):
        _run(base.cad_codes.delete_many({}))
        c.post("/api/cad/pilote/code", json={"telephone": "70000000"})
        return c.post("/api/cad/pilote/entrer", json={"telephone": "70000000", "code": codes[-1][1], "memoriser": memoriser, "poste": "Chrome"}).json()

    long, court = entrer(True), entrer(False)
    assert long["expire_le"][:10] > court["expire_le"][:10]
    h = {"x-cad-pilote": long["jeton"]}
    postes = c.get("/api/cad/pilote/postes-memorises", headers=h).json()["postes"]
    assert len(postes) == 2 and sum(p["courant"] for p in postes) == 1
    # code d'ajout : aucun envoi WhatsApp, et un code WhatsApp demandé ensuite ne le remplace pas
    envois = len(codes)
    ajout = c.post("/api/cad/pilote/code-ajout", headers=h).json()
    c.post("/api/cad/streamer/code", json={"telephone": "70000000"})
    assert len(codes) == envois
    r = c.post("/api/cad/streamer/rattacher", json={"telephone": ajout["telephone"], "code": ajout["code"], "empreinte": "c" * 32})
    assert r.status_code == 200, r.text
    # oubli d'un poste, puis révocation de l'abonnement
    autre = next(p for p in postes if not p["courant"])
    assert c.delete(f"/api/cad/pilote/postes-memorises/{autre['id']}", headers=h).status_code == 200
    assert c.get("/api/cad/pilote/postes-memorises", headers={"x-cad-pilote": court["jeton"]}).status_code == 401
    assert c.put(f"/api/admin/cad/comptes/{compte['id']}", json={"statut": "revoquee"}).status_code == 200
    c.put(f"/api/admin/cad/comptes/{compte['id']}", json={"statut": "active"})
    assert c.get("/api/cad/pilote/postes-memorises", headers=h).status_code == 401


def test_pc_windows_et_acces_sans_surveillance():
    client, base = _app()
    c, codes = _cad(base)
    _compte(c)
    _run(base.cad_codes.delete_many({}))
    c.post("/api/cad/streamer/code", json={"telephone": "70000000"})
    jeton = c.post("/api/cad/streamer/rattacher", json={"telephone": "70000000", "code": codes[-1][1], "empreinte": "d" * 32,
                                                        "nom": "BUREAU-1", "systeme": "windows", "sans_surveillance": True}).json()["jeton"]
    entetes = {"x-cad-appareil": jeton}
    client.get("/api/controle-distance/poste/demande", headers=entetes)
    _run(base.cad_codes.delete_many({}))
    c.post("/api/cad/pilote/code", json={"telephone": "70000000"})
    p = {"x-cad-pilote": c.post("/api/cad/pilote/entrer", json={"telephone": "70000000", "code": codes[-1][1]}).json()["jeton"]}
    appareil = client.get("/api/cad/pilote/appareils", headers=p).json()["appareils"][0]
    assert appareil["systeme"] == "windows"
    url = "/api/cad/pilote/controle-distance"
    sid = client.post(f"{url}/sessions", json={"poste_id": appareil["poste_id"], "mode": "controler"}, headers=p).json()["session_id"]
    demande = client.get("/api/controle-distance/poste/demande", headers=entetes).json()["demande"]
    assert demande["sans_surveillance"] is True and demande["session_id"] == sid
    r = client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True, "automatique": True}, headers=entetes)
    assert r.status_code == 200, r.text
    client.post(f"{url}/sessions/{sid}/arreter", headers=p)
    # le PC retire l'autorisation : plus d'accord automatique
    assert c.post("/api/cad/streamer/surveillance", json={"sans_surveillance": False}, headers=entetes).status_code == 200
    sid = client.post(f"{url}/sessions", json={"poste_id": appareil["poste_id"], "mode": "controler"}, headers=p).json()["session_id"]
    r = client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True, "automatique": True}, headers=entetes)
    assert r.status_code == 403
    from routes import controle_distance as cd
    assert not cd.accord_seul({"sans_surveillance": True, "appareil": {"id": "a"}}, {"par_abonne": False})   # le support n'est jamais accepté seul
