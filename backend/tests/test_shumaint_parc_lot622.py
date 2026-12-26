# Lot 622 — les maintenances de ShuMaint arrivent dans le parc informatique du client.
import asyncio

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from routes.shumaint_machines import setup_shumaint_machines_routes
from shumaint_parc import nettoyer_materiel, recommandations


def test_inventaire_et_intervention_du_jour():
    db = AsyncMongoMockClient()["essai_parc"]
    boucle = asyncio.new_event_loop()
    boucle.run_until_complete(db.users.insert_one({"id": "c1", "role": "client", "company": "Clinique Essai", "client_code": "CLE"}))
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_shumaint_machines_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"})
    app.include_router(api)
    poste = {"empreinte": "c" * 64, "machine": "PC-ESSAI", "systeme": "Windows 10", "version": "1.44.0",
             "materiel": {"fabricant": "HP", "modele": "EliteDesk", "serie": "ABC123", "mac": "aa-bb-cc-dd-ee-ff", "portable": False}}
    op = lambda nom, res: {**poste, "categorie": "operation", "donnees": {"nom": nom, "resultat": res}}
    lire = lambda coll: boucle.run_until_complete(db[coll].find({}, {"_id": 0}).to_list(50))
    with TestClient(app) as c:
        c.post("/api/shumaint/machine", json=poste)
        mid = c.get("/api/admin/shumaint-machines").json()["machines"][0]["id"]
        assert lire("parc_equipements") == []                                  # rien avant le rattachement
        c.put(f"/api/admin/shumaint-machines/{mid}", json={"client_id": "c1"})
        [eq] = lire("parc_equipements")
        assert eq["numero_inventaire"] == "PARC-CLE-0001" and eq["adresse_mac"] == "AA:BB:CC:DD:EE:FF" and eq["numero_serie"] == "ABC123"
        assert c.post("/api/shumaint/mesures", json=op("Test de surface", "Aucune zone illisible")).json() == {"associe": True}
        c.post("/api/shumaint/mesures", json=op("Optimisation", "ÉCHEC : accès refusé"))
        [iv] = lire("parc_interventions")
        assert iv["numero"].startswith("INT-CLE-") and iv["equipement_ids"] == [eq["id"]] and iv["resultat"] == "2 opération(s), dont 1 en échec."
        assert "Test de surface : Aucune zone illisible" in iv["actions"]
        # Rapport partagé : l'intervention n'est plus modifiée, une autre est ouverte
        boucle.run_until_complete(db.parc_interventions.update_one({"id": iv["id"]}, {"$set": {"rapport": {"jeton": "x"}}}))
        c.post("/api/shumaint/mesures", json=op("Nettoyage", "Terminé"))
        assert len(lire("parc_interventions")) == 2 and len(lire("parc_equipements")) == 1
        assert c.get("/api/admin/shumaint-machines").json()["machines"][0]["inventaire"] == "PARC-CLE-0001"


def test_materiel_de_remplissage_ecarte_et_recommandation():
    assert nettoyer_materiel({"serie": "To Be Filled By O.E.M.", "mac": "nimporte", "portable": "oui"}) == {}
    assert "remplacer" in recommandations({"disques": [{"modele": "X", "verdict": "critique"}]})
    assert recommandations(None) is None
