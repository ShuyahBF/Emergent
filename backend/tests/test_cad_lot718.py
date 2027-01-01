"""Lot 718 — techniciens autorisés par abonnement (1 par défaut, 5 au plus) et spectateurs d'une prise en main."""
from tests.test_cad_lot698 import _app, _cad, _compte, _rattacher, _run


def _entrer(c, codes, base, numero):
    _run(base.cad_codes.delete_many({}))
    assert c.post("/api/cad/pilote/code", json={"telephone": numero}).status_code == 200
    r = c.post("/api/cad/pilote/entrer", json={"telephone": numero, "code": codes[-1][1]})
    assert r.status_code == 200, r.text
    return {"x-cad-pilote": r.json()["jeton"]}


def test_techniciens_autorises_et_spectateur():
    client, base = _app()
    c, codes = _cad(base)
    compte = _compte(c, postes=2)
    titulaire = _entrer(c, codes, base, "70000000")
    ajout = {"nom": "OUEDRAOGO Ali", "numero": "76000000"}
    # un seul technicien par défaut : le titulaire
    assert c.post("/api/cad/pilote/techniciens", json=ajout, headers=titulaire).status_code == 409
    assert c.put(f"/api/admin/cad/comptes/{compte['id']}", json={"techniciens_max": 6}).status_code == 422
    assert c.put(f"/api/admin/cad/comptes/{compte['id']}", json={"techniciens_max": 2}).status_code == 200
    r = c.post("/api/cad/pilote/techniciens", json=ajout, headers=titulaire)
    assert r.status_code == 200 and r.json()["techniciens"][0]["numero"] == "+22676000000"
    assert c.post("/api/cad/pilote/techniciens", json={"nom": "X", "numero": "77000000"}, headers=titulaire).status_code == 409
    technicien = _entrer(c, codes, base, "76000000")
    # le technicien pilote mais ne gère pas l'abonnement
    assert c.post("/api/cad/pilote/techniciens", json=ajout, headers=technicien).status_code == 403
    jeton = _rattacher(c, codes, base).json()["jeton"]
    entetes = {"x-cad-appareil": jeton}
    client.get("/api/controle-distance/poste/demande", headers=entetes)
    poste = client.get("/api/cad/pilote/appareils", headers=technicien).json()["appareils"][0]["poste_id"]
    url = "/api/cad/pilote/controle-distance/sessions"
    sid = client.post(url, json={"poste_id": poste, "mode": "controler"}, headers=titulaire).json()["session_id"]
    ok = client.post(f"/api/controle-distance/poste/sessions/{sid}/reponse", json={"accepte": True}, headers=entetes).json()
    maitre = client.get(f"{url}/{sid}", headers=titulaire).json()["jeton"]
    billet = client.post(url, json={"poste_id": poste, "mode": "controler"}, headers=technicien).json()
    assert billet["observateur"] and billet["session_id"] == sid
    with client.websocket_connect("/api/ws/controle-distance") as wp, client.websocket_connect("/api/ws/controle-distance") as wt:
        wp.send_json({"type": "auth", "role": "poste", "session_id": sid, "jeton": ok["jeton"]})
        assert wp.receive_json()["type"] == "pret"
        wt.send_json({"type": "auth", "role": "technicien", "session_id": sid, "jeton": maitre})
        assert wt.receive_json()["type"] == "pret"
        assert wp.receive_json()["type"] == "debut" and wt.receive_json()["type"] == "debut"
        with client.websocket_connect("/api/ws/controle-distance") as wo:
            wo.send_json({"type": "auth", "role": "observateur", "session_id": sid, "jeton": billet["jeton"]})
            assert wo.receive_json() == {"type": "pret", "mode": "voir", "role": "technicien"}
            assert wo.receive_json()["type"] == "debut"
            assert "regarde aussi" in wp.receive_json()["texte"] and wp.receive_json()["type"] == "image_complete"
            tuile = bytes([1]) + bytes(12)
            wp.send_bytes(tuile)
            assert wt.receive_bytes() == tuile and wo.receive_bytes() == tuile
            wo.send_json({"type": "souris", "x": 1, "y": 1})      # un spectateur ne commande rien
            wo.send_json({"type": "ping", "t": 5})
            assert wo.receive_json() == {"type": "pong", "t": 5}
    # retiré : son accès tombe
    assert c.delete("/api/cad/pilote/techniciens/22676000000", headers=titulaire).status_code == 200
    assert client.get("/api/cad/pilote/appareils", headers=technicien).status_code == 401
