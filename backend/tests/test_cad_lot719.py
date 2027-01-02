"""Lot 719 — mur d'écrans : la télé est reliée par un code, ne voit que les appareils du compte, en mode « voir »."""
from tests.test_cad_lot698 import _app, _cad, _compte, _rattacher, _run
from tests.test_cad_lot718 import _entrer


def test_tele_reliee_par_code_puis_regarde():
    client, base = _app()
    c, codes = _cad(base)
    _compte(c, postes=2)
    titulaire = _entrer(c, codes, base, "70000000")
    jeton = _rattacher(c, codes, base).json()["jeton"]
    entetes = {"x-cad-appareil": jeton}
    client.get("/api/controle-distance/poste/demande", headers=entetes)
    assert "Mur d'écrans" in client.get("/api/assistance-mur/tv").text
    tele = client.post("/api/assistance-mur/nouveau").json()
    t = {"x-tele": tele["secret"]}
    assert client.get("/api/assistance-mur/etat", headers=t).json() == {"relie": False, "code": tele["code"]}
    assert client.get("/api/assistance-mur/etat").status_code == 401
    # pas reliée : elle ne regarde rien
    assert client.post("/api/assistance-mur/sessions", json={"poste_id": "cad-x"}, headers=t).status_code == 401
    assert client.post("/api/cad/pilote/teles", json={"code": "000000" if tele["code"] != "000000" else "111111"}, headers=titulaire).status_code == 404
    assert client.post("/api/cad/pilote/teles", json={"code": tele["code"], "nom": "Salon"}, headers=titulaire).status_code == 200
    etat = client.get("/api/assistance-mur/etat", headers=t).json()
    assert etat["relie"] and len(etat["appareils"]) == 1 and etat["code"] == tele["code"]     # code retenu
    assert client.get("/api/cad/pilote/teles", headers=titulaire).json()["teles"][0]["code"] == tele["code"]
    assert client.post("/api/assistance-mur/sessions", json={"poste_id": "loois-autre"}, headers=t).status_code == 404
    sid = client.post("/api/assistance-mur/sessions", json={"poste_id": etat["appareils"][0]["poste_id"]}, headers=t).json()["session_id"]
    s = _run(base.controle_distance_sessions.find_one({"id": sid}))
    assert s["mode"] == "voir" and s["sans_video"] and s["client_id"] is None
    client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True}, headers=entetes)
    assert client.get(f"/api/assistance-mur/sessions/{sid}", headers=t).json()["jeton"]
    assert client.post(f"/api/assistance-mur/sessions/{sid}/arreter", headers=t).status_code == 200
    # détachée : la télé n'a plus accès
    ident = client.get("/api/cad/pilote/teles", headers=titulaire).json()["teles"][0]["id"]
    assert client.delete(f"/api/cad/pilote/teles/{ident}", headers=titulaire).status_code == 200
    assert client.get("/api/assistance-mur/etat", headers=t).status_code == 401


def test_tele_du_support_voit_aussi_les_machines_windows():
    """Liaison par le super-administrateur : tous les postes du support, Windows compris (l'abonné ne voit que les siens)."""
    import hashlib
    client, base = _app()
    c, codes = _cad(base)
    _run(base.support_loois_postes.insert_one({"id": "win-1", "nom": "XERVEUR", "cle_client_code": "PHL"}))
    tele = client.post("/api/assistance-mur/nouveau").json()
    secret_h = hashlib.sha256(tele["secret"].encode()).hexdigest()
    _compte(c, postes=2)
    titulaire = _entrer(c, codes, base, "70000000")
    r = client.post("/api/cad/pilote/teles", json={"code": tele["code"]}, headers=titulaire)
    assert r.status_code == 200, r.text
    t = {"x-tele": tele["secret"]}
    assert client.get("/api/assistance-mur/etat", headers=t).json()["appareils"] == []
    _run(base.users.insert_one({"id": "super-1", "email": "admin@sawalismartsystems.com", "role": "admin"}))
    _run(base.assistance_teles.update_one({"secret_h": secret_h}, {"$set": {"proprietaire": {"type": "support", "user_id": "super-1"}}}))
    r = client.get("/api/assistance-mur/etat", headers=t)
    assert r.status_code == 200, r.text
    assert "XERVEUR" in [a["nom"] for a in r.json()["appareils"]]
