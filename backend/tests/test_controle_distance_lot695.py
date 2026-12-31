"""Lot 695 — forcer la déconnexion d'une prise en main restée ouverte.

Lancer : cd backend && python -m pytest tests/test_controle_distance_lot695.py -q
"""
from tests.test_controle_distance_lot282 import _app, _run, _session, TECH


def test_l_administrateur_force_la_session_d_un_autre():
    client, base, _ = _app()
    sid, _jp, _jt = _session(client)
    _run(base.controle_distance_sessions.update_one({"id": sid}, {"$set": {"technicien_id": "x", "technicien_nom": "Autre"}}))
    r = client.post("/api/controle-distance/sessions", json={"poste_id": "p1"}, headers=TECH)
    assert r.status_code == 409 and r.json()["detail"]["peut_forcer"] and "Autre" in r.json()["detail"]["message"]
    r = client.post("/api/controle-distance/sessions", json={"poste_id": "p1", "forcer": True}, headers=TECH)
    assert r.status_code == 200 and r.json()["session_id"] != sid
    ancienne = _run(base.controle_distance_sessions.find_one({"id": sid}))
    assert ancienne["statut"] == "terminee" and ancienne["motif_fin"].startswith("déconnexion forcée par")
