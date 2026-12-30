"""Lot 672 — deux serveurs de même nom chez deux clients : chacun sa fiche, la demande va au bon serveur."""
from tests.test_controle_distance_lot131 import CLE_A, CLE_B, TECH, _app, _run

from routes.controle_distance import id_fiche_service


def _service(cle):
    """En-têtes du service Windows d'un serveur « XERVEUR » sans nom de site."""
    return {"x-loois-cle": cle, "x-loois-ecole": "XERVEUR", "x-loois-poste": "XERVEUR", "x-loois-agent": "service"}


def test_homonymes_chacun_sa_fiche_et_sa_demande():
    client, base = _app()
    for cle in (CLE_A, CLE_B):
        client.get("/api/controle-distance/poste/demande", headers=_service(cle))
    fiches = _run(base.support_loois_postes.find({"poste": "XERVEUR"}).to_list(None))
    assert sorted(f["cle_client_code"] for f in fiches) == ["A", "B"]
    # La demande faite sur la fiche du client B n'est remise qu'au serveur de B
    pid = id_fiche_service("B", "XERVEUR", "XERVEUR")
    r = client.post("/api/controle-distance/sessions", json={"poste_id": pid, "mode": "controler"}, headers=TECH)
    assert r.status_code == 200, r.text
    assert client.get("/api/controle-distance/poste/demande", headers=_service(CLE_A)).json()["demande"] is None
    d = client.get("/api/controle-distance/poste/demande", headers=_service(CLE_B)).json()
    assert d["demande"]["session_id"] == r.json()["session_id"]


def test_l_ancienne_fiche_partagee_disparait():
    client, base = _app()
    from routes.support_loois import poste_id
    ancien = poste_id("XERVEUR", "XERVEUR", "")
    _run(base.support_loois_postes.insert_one(
        {"id": ancien, "agent_service": True, "ecole": "XERVEUR", "poste": "XERVEUR", "cle_client_code": "A",
         "client_id": "un-client"}))
    client.get("/api/controle-distance/poste/demande", headers=_service(CLE_A))
    assert _run(base.support_loois_postes.find_one({"id": ancien})) is None
    neuve = _run(base.support_loois_postes.find_one({"id": id_fiche_service("A", "XERVEUR", "XERVEUR")}))
    # Sans nom de site, le client retenu sur l'ancienne fiche n'est pas repris
    assert neuve and "client_id" not in neuve
