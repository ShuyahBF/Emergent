"""Lot 677 — l'identifiant Windows mémorisé suit l'ordinateur (client + nom de machine), même si le nom du site change."""
from tests.test_controle_distance_lot135 import TECH, _app, _run


def test_identifiant_retrouve_sous_un_autre_nom_de_site():
    client, base, _, _ = _app()
    url = "/api/controle-distance/postes/{}/identifiants"
    assert client.put(url.format("p1"), json={"utilisateur": "marie", "mot_de_passe": "S3cret!"}, headers=TECH).status_code == 200
    fiche = _run(base.support_loois_postes.find_one({"id": "p1"}, {"_id": 0}))
    # Même ordinateur du même client, autre nom de site (clinique / pharmacie) : autre fiche, même identifiant
    _run(base.support_loois_postes.insert_one({**fiche, "id": "p9", "ecole": "Autre site"}))
    assert client.get(url.format("p9"), headers=TECH).json()["utilisateur"] == "marie"
    # Un homonyme d'un AUTRE client ne le voit jamais
    _run(base.support_loois_postes.insert_one({**fiche, "id": "p8", "cle_client_code": "AUTRE"}))
    assert not client.get(url.format("p8"), headers=TECH).json()["enregistre"]
    # « Oublier » depuis une fiche l'oublie pour l'ordinateur
    assert client.delete(url.format("p9"), headers=TECH).status_code == 200
    assert not client.get(url.format("p1"), headers=TECH).json()["enregistre"]
