"""Lot 634 — tarif par client, échéancier et paiement déclaré par l'apprenant."""
import centre_formation as cf
from tests.test_centre_formation_lot504 import ETAT, SUPER, _inscrire, _monter_un_tiroir, client  # noqa: F401

SALLE = {"payant": True, "cout": 30000, "tarifs_clients": [{"client_id": "c1", "cout": 15000}],
         "echeances": [{"date": "2026-01-10", "montant": 10000}, {"date": "2026-02-10", "montant": 20000}]}


def test_tarif_client_et_echeancier():
    avant = cf.situation_salle(SALLE, [{"montant": 10000}], jour="2026-01-05")
    assert avant["ouvert"] and avant["cout"] == 30000 and avant["echeance"] == {"date": "2026-02-10", "montant": 20000}
    assert not cf.situation_salle(SALLE, [{"montant": 9000}], jour="2026-01-05")["ouvert"]      # la 1re tranche est toujours exigée
    assert not cf.situation_salle(SALLE, [{"montant": 10000}], jour="2026-02-11")["ouvert"]     # 2e tranche échue
    assert cf.situation_salle(SALLE, [{"montant": 15000}], client_id="c1", jour="2026-03-01")["ouvert"]     # tarif du client
    attente = cf.situation_salle(SALLE, [{"montant": 10000, "statut": "attente"}], jour="2026-01-05")
    assert not attente["ouvert"] and attente["en_attente"] == 10000 and attente["paye"] == 0     # déclaré : pas compté
    assert cf.echeances_valides([{"date": "2026-01-10", "montant": 10000}], 30000) is None       # la somme doit faire le coût
    assert cf.echeances_valides(SALLE["echeances"], 30000) == SALLE["echeances"]


def test_paiement_declare_puis_decide(client):
    salle = client.post("/api/centre/admin/salles", json={"type": "formation", "nom": "Payante", "publie": True, "payant": True, "cout": 5000}).json()
    db = ETAT["db"]
    apprenant = _inscrire(client).json()["user"]
    ETAT["utilisateur"] = client.portal.call(db.users.find_one, {"id": apprenant["id"]}, {"_id": 0})
    corps = {"date": "2026-12-20", "montant": 5000, "moyen": "orange_money", "reference": "PP261220.1111.A0001"}
    url = f"/api/centre/salles/{salle['id']}/paiements"
    r = client.post(url, json=corps)
    assert r.status_code == 200 and r.json()["statut"] == "attente", r.text
    assert client.post(url, json=corps).status_code == 409                          # même référence : refusée
    assert client.post(url, json={**corps, "reference": "ab"}).status_code == 400
    ETAT["utilisateur"] = SUPER
    liste = client.get("/api/centre/admin/paiements/attente").json()["paiements"]
    assert len(liste) == 1 and liste[0]["apprenant"] == "BADINI Awa" and liste[0]["salle"] == "Payante"
    d = client.post(f"/api/centre/admin/paiements/{liste[0]['id']}/decision", json={"accepte": True})
    assert d.status_code == 200, d.text
    assert client.get(f"/api/centre/admin/apprenants/{apprenant['id']}/paiements").json()["salles"][0]["ouvert"] is True
