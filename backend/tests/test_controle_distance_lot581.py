"""Lot 581 — contrôle à distance : changer le client / tenant à tout moment, dernière machine contrôlée repérable.

Lancer : cd backend && python -m pytest tests/test_controle_distance_lot581.py -q
"""
from tests.test_controle_distance_lot282 import _app, _run, _session, TECH, AUTRE


def test_changer_le_client_en_cours_de_prise_en_main():
    client, base, _ = _app()
    _run(base.users.insert_one({"id": "cli-2", "role": "client", "company": "Pharmacie B"}))
    sid, _jp, _jt = _session(client)
    # le poste appartenait à « Clinique A » ; le technicien découvre que c'est en fait « Pharmacie B »
    r = client.put(f"/api/controle-distance/sessions/{sid}/client", json={"client_id": "cli-2"}, headers=TECH)
    assert r.status_code == 200 and r.json()["client_nom"] == "Pharmacie B" and not r.json()["inchange"]
    s = _run(base.controle_distance_sessions.find_one({"id": sid}))
    assert s["client_id"] == "cli-2" and s["client_nom"] == "Pharmacie B"
    # le poste suit (prochaines prises en main) et le fil d'activité garde la trace
    assert _run(base.support_loois_postes.find_one({"id": "p1"}))["client_id"] == "cli-2"
    assert _run(base.activity_events.count_documents({"action": "client_change"})) >= 1
    # l'état de la session rend le nouveau client
    assert client.get(f"/api/controle-distance/sessions/{sid}", headers=TECH).json()["client_nom"] == "Pharmacie B"
    # même client : rien à faire ; client inconnu : 404 ; compte non technicien : 403
    assert client.put(f"/api/controle-distance/sessions/{sid}/client", json={"client_id": "cli-2"}, headers=TECH).json()["inchange"]
    assert client.put(f"/api/controle-distance/sessions/{sid}/client", json={"client_id": "zzz"}, headers=TECH).status_code == 404
    assert client.put(f"/api/controle-distance/sessions/{sid}/client", json={"client_id": "cli-2"}, headers=AUTRE).status_code == 403


def test_la_liste_des_postes_rend_la_derniere_prise_en_main_du_technicien():
    client, _base, _ = _app()
    assert client.get("/api/controle-distance/postes", headers=TECH).json()["derniere_prise_en_main"] is None
    sid, _jp, _jt = _session(client)
    d = client.get("/api/controle-distance/postes", headers=TECH).json()["derniere_prise_en_main"]
    assert d["poste_id"] == "p1" and d["numero"].startswith("CD-")
    # un compte non technicien n a pas accès à cette « dernière machine »
    assert client.get("/api/controle-distance/postes", headers=AUTRE).status_code == 403
