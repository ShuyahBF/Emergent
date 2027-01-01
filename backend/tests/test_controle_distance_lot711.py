"""Lot 711 — installation silencieuse de SAWALI Assistance par le service Loois, seulement s'il est absent."""
import hashlib
from pathlib import Path

import assistance_windows
from tests.test_controle_distance_lot131 import CLE_A, CLE_B, TECH, _app, _run

from routes.controle_distance import id_fiche_service

SONDAGE = "/api/controle-distance/poste/demande"


def _service(cle=CLE_A, assistance="non"):
    h = {"x-loois-cle": cle, "x-loois-ecole": "CAISSE", "x-loois-poste": "CAISSE", "x-loois-agent": "service"}
    return {**h, "x-loois-assistance": assistance} if assistance else h


ORDRE = {"sha256": assistance_windows.SHA256, "version": assistance_windows.VERSION}


def _sans_automatisme(client):
    r = client.put("/api/controle-distance/reglages", json={"assistance_auto": False}, headers=TECH)
    assert r.status_code == 200 and r.json()["assistance_auto"] is False


def _sonder(version_posee):
    client, base = _app()
    return client.get(SONDAGE, headers=_service(assistance=version_posee)).json(), client, base


def test_automatique_poste_sans_le_programme_et_ancienne_version():
    assert _sonder("non")[0]["installer_assistance"] == ORDRE
    assert _sonder("1.3.0")[0]["installer_assistance"] == ORDRE
    assert "installer_assistance" not in _sonder("1.4.0")[0]
    assert "installer_assistance" not in _sonder(None)[0]        # service Loois trop ancien


def test_programme_retire_par_le_client_pas_reinstalle():
    reponse, client, base = _sonder("1.4.0")
    pid = id_fiche_service("A", "CAISSE", "CAISSE")
    assert _run(base.support_loois_postes.find_one({"id": pid}))["assistance_eu"] is True
    _run(base.support_loois_postes.update_one({"id": pid}, {"$set": {"assistance": "non"}}))
    assert "installer_assistance" not in client.get(SONDAGE, headers=_service()).json()


def test_version_publique_sans_connexion():
    client, _ = _app()
    r = client.get("/api/controle-distance/assistance-windows")
    assert r.status_code == 200 and r.json() == ORDRE


def test_empreinte_du_programme_publie():
    exe = Path(__file__).resolve().parents[2] / "frontend" / "public" / "telechargements" / "SawaliAssistance.exe"
    assert hashlib.sha256(exe.read_bytes()).hexdigest() == assistance_windows.SHA256


def test_route_reservee_au_super_admin(monkeypatch):
    import routes.controle_distance as cd
    monkeypatch.setattr(cd, "est_super_admin", lambda user: False)
    client, _ = _app()
    client.get(SONDAGE, headers=_service())
    pid = id_fiche_service("A", "CAISSE", "CAISSE")
    r = client.post(f"/api/controle-distance/postes/{pid}/installer-assistance", headers=TECH)
    assert r.status_code == 403, r.text


def test_ordre_remis_puis_compte_rendu(monkeypatch):
    import routes.controle_distance as cd
    monkeypatch.setattr(cd, "est_super_admin", lambda user: True)
    client, base = _app()
    _sans_automatisme(client)
    pid = id_fiche_service("A", "CAISSE", "CAISSE")
    url = f"/api/controle-distance/postes/{pid}/installer-assistance"
    assert "installer_assistance" not in client.get(SONDAGE, headers=_service()).json()
    assert client.post(url, headers=TECH).status_code == 200
    # Le poste reçoit l'ordre avec l'empreinte ; la clé d'un autre client ne le reçoit pas
    assert client.get(SONDAGE, headers=_service()).json()["installer_assistance"] == ORDRE
    assert "installer_assistance" not in client.get(SONDAGE, headers=_service(CLE_B)).json()
    autre = client.post("/api/controle-distance/poste/assistance", json={"etat": "installee"}, headers=_service(CLE_B))
    assert autre.status_code == 404
    r = client.post("/api/controle-distance/poste/assistance", json={"etat": "installee", "version": "1.4.0"}, headers=_service())
    assert r.status_code == 200, r.text
    fiche = _run(base.support_loois_postes.find_one({"id": pid}))
    assert fiche["assistance"] == "1.4.0" and fiche["assistance_ordre"]["etat"] == "installee"
    # Déjà installé : plus d'ordre, et une nouvelle demande est refusée
    assert client.post(url, headers=TECH).status_code == 409


def test_refus_si_deja_installe_ou_service_ancien(monkeypatch):
    import routes.controle_distance as cd
    monkeypatch.setattr(cd, "est_super_admin", lambda user: True)
    client, _ = _app()
    pid = id_fiche_service("A", "CAISSE", "CAISSE")
    url = f"/api/controle-distance/postes/{pid}/installer-assistance"
    client.get(SONDAGE, headers=_service(assistance=None))
    r = client.post(url, headers=TECH)
    assert r.status_code == 409 and "mis à jour" in r.json()["detail"]
    client, _ = _app()
    client.get(SONDAGE, headers=_service(assistance="1.4.0"))
    r = client.post(url, headers=TECH)
    assert r.status_code == 409 and "déjà installé" in r.json()["detail"]
