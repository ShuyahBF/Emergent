"""Lot 633 — attestation de réussite (conditions, PDF, vérification publique) et rappel d'examen par WhatsApp."""
import time

import centre_attestations as ca
import centre_formation as cf
from tests.test_centre_formation_lot504 import ETAT, SUPER, _attendre, _inscrire, _monter_un_tiroir, client  # noqa: F401


def test_conditions_de_l_attestation():
    echec = {"reussie": False, "pourcentage": 40}
    lue = {"reussie": True, "pourcentage": 100, "corrige_vu_avant": True}          # corrigé lu avant : ne compte pas
    libre = {"reussie": True, "pourcentage": 80, "corrige_vu_avant": False}
    examen = {"reussie": True, "pourcentage": 75, "examen_id": "e1", "corrige_vu_avant": True}
    assert ca.tentative_retenue([echec, lue]) is None
    assert ca.tentative_retenue([echec, lue, libre]) is libre
    assert ca.tentative_retenue([libre, examen]) is examen
    assert ca.pdf_attestation({"nom": "BADINI Awa", "tiroir": "Aizenta", "salle": "Formations", "pourcentage": 80, "date": "27/12/2026",
                               "code": ca.nouveau_code()}, "https://exemple.invalid/centre/attestation/X").startswith(b"%PDF")


def test_attestation_puis_rappel(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    db = ETAT["db"]
    r = client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/questions",
                    json={"enonce": "Où enregistre-t-on une vente ?", "choix": ["À la caisse", "Au stock"], "bonne": 0, "statut": "publiee"})
    assert r.status_code == 200, r.text
    client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/questions/publier")
    qid = client.get(f"/api/centre/admin/tiroirs/{tiroir['id']}/detail").json()["questions"][0]["id"]
    apprenant = _inscrire(client).json()["user"]
    ETAT["utilisateur"] = client.portal.call(db.users.find_one, {"id": apprenant["id"]}, {"_id": 0})
    url = f"/api/centre/tiroirs/{tiroir['id']}"
    assert client.get(f"{url}/attestation").status_code == 404                     # rien de réussi
    r = client.post(f"{url}/evaluation", json={"reponses": {qid: 0}})
    assert r.status_code == 200 and r.json()["reussie"] is True, r.text
    assert client.get(url).json()["attestation"] is True
    pdf = client.get(f"{url}/attestation")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF"), pdf.text
    client.get(f"{url}/attestation")                                              # même attestation, pas une seconde
    fiches = client.portal.call(db[ca.COL_ATTESTATIONS].find({}, {"_id": 0}).to_list, 10)
    assert len(fiches) == 1
    vu = client.get(f"/api/centre/public/attestations/{fiches[0]['code'].lower()}").json()
    assert vu["nom"] == "BADINI Awa" and vu["tiroir"] == "Aizenta" and "user_id" not in vu and "libre" in vu["condition"]
    assert client.get("/api/centre/public/attestations/AAAA-BBBB-CCCC").status_code == 404

    # ---- rappel d'examen ----
    ETAT["utilisateur"] = SUPER
    debut = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() + 3 * 86400))
    ex = client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/examens", json={"titre": "Examen final", "debut": debut, "duree_min": 60, "tolerance_min": 15}).json()["examen"]
    apercu = client.get(f"/api/centre/admin/examens/{ex['id']}/rappel").json()
    assert apercu["destinataires"] == 1 and "Examen final" in apercu["message"], apercu
    assert client.post(f"/api/centre/admin/examens/{ex['id']}/rappel").json()["destinataires"] == 1
    _attendre(client, lambda: ETAT.get("textes"))
    assert ETAT["textes"][0][0] == "22670123456"
    assert client.post(f"/api/centre/admin/examens/{ex['id']}/rappel").status_code == 409          # pas deux fois de suite
