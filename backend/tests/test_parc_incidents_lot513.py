"""Lot 513 — Pannes du parc informatique, déclaration par WhatsApp (comme GeMAO) et MTTR. MongoDB simulé, horloge simulée.
Lancer : cd backend && python -m pytest tests/test_parc_incidents_lot513.py -q"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI, HTTPException, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.parc_incidents as pin  # noqa: E402
import routes.parc_informatique as pi  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 9, 30, 8, 0, tzinfo=UTC)
USERS = {"admin": {"id": "admin", "role": "admin", "full_name": "Admin SAWALI"},
         "phl": {"id": "phl", "role": "pharmacien", "company": "Pharmacie PHL", "client_code": "PHL", "whatsapp_number": "+226 70 11 22 33",
                 "features": {"parc_informatique": True}},
         "amy": {"id": "amy", "role": "pharmacien", "company": "Pharmacie AMY", "client_code": "AMY", "whatsapp_number": "+226 70 99 88 77",
                 "features": {"parc_informatique": True}},
         "sans": {"id": "sans", "role": "client", "client_code": "SAN"}}


def h(u):
    return {"X-User": u}


@pytest.fixture()
def env(monkeypatch):
    db = mongomock_motor.AsyncMongoMockClient()["sawali_pannes513"]
    horloge = {"t": T0}
    for module in (pi, pin):
        monkeypatch.setattr(module, "_maintenant", lambda: horloge["t"].replace(microsecond=0).isoformat())

    async def get_user(request: Request):
        u = USERS.get(request.headers.get("X-User", ""))
        if not u:
            raise HTTPException(status_code=401)
        return u

    async def fonction_active(user, cle):
        return user["id"] != "sans"

    notifications = []

    async def notifier(sujet, texte):
        notifications.append((sujet, texte))

    api = APIRouter(prefix="/api")
    pi.attach_parc_routes(api=api, db=db, get_current_user=get_user, fonction_active=fonction_active, notifier_admin=notifier)
    pin.attach_parc_incidents_routes(api=api, db=db, get_current_user=get_user, fonction_active=fonction_active, notifier_admin=notifier)
    app = FastAPI()
    app.include_router(api)
    c = TestClient(app).__enter__()
    c.portal.call(db.users.insert_many, [dict(u) for u in USERS.values()])

    def avancer(minutes):
        horloge["t"] += timedelta(minutes=minutes)

    yield {"c": c, "db": db, "avancer": avancer, "notifications": notifications}
    c.__exit__(None, None, None)


def equipement(c, compte="phl", **extra):
    r = c.post("/api/me/parc/equipements", headers=h("admin"), json={"compte_client_id": compte, "categorie": "Imprimante", "fabricant": "HP",
                                                                      "modele": "LaserJet", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def etat(env, eid):
    return env["c"].portal.call(env["db"].parc_equipements.find_one, {"id": eid})["etat"]


# ---- Calculs purs ---------------------------------------------------------------------------------
def iso(d):
    return d.isoformat()


def test_statistiques_mttr_mtta_mtbf_disponibilite():
    fin = datetime(2026, 10, 31, tzinfo=UTC)
    debut = fin - timedelta(days=30)
    cree = iso(debut - timedelta(days=100))
    eqs = [{"id": "e1", "numero_inventaire": "PARC-X-0001", "categorie": "Imprimante", "site": "Siège", "cree_le": cree},
           {"id": "e2", "numero_inventaire": "PARC-X-0002", "categorie": "Imprimante", "site": "Annexe", "cree_le": cree},
           {"id": "e3", "numero_inventaire": "PARC-X-0003", "categorie": "Serveur", "site": "Siège", "cree_le": cree}]
    t = debut + timedelta(days=5)
    incs = [
        {"equipement_id": "e1", "statut": "retabli", "signale_le": iso(t), "pris_en_charge_le": iso(t + timedelta(minutes=10)), "retabli_le": iso(t + timedelta(minutes=60))},
        {"equipement_id": "e2", "statut": "retabli", "signale_le": iso(t), "pris_en_charge_le": iso(t + timedelta(minutes=30)), "retabli_le": iso(t + timedelta(minutes=180))},
        {"equipement_id": "e2", "statut": "annule", "signale_le": iso(t), "retabli_le": None},                       # annulée : ignorée
        {"equipement_id": "e3", "statut": "signale", "signale_le": iso(fin - timedelta(hours=2)), "retabli_le": None},  # encore ouverte
        {"equipement_id": "e1", "statut": "retabli", "signale_le": iso(debut - timedelta(days=40)), "retabli_le": iso(debut - timedelta(days=40) + timedelta(hours=1))},  # hors fenêtre
    ]
    s = pin.statistiques(eqs, incs, debut, fin, "categorie")
    g = {x["cle"]: x for x in s["groupes"]}
    assert g["Imprimante"]["nb_pannes"] == 2 and g["Imprimante"]["nb_retablis"] == 2
    assert g["Imprimante"]["mttr_min"] == 120 and g["Imprimante"]["mttr_median_min"] == 120      # (60 + 180) / 2
    assert g["Imprimante"]["mtta_min"] == 20                                                       # (10 + 30) / 2
    assert g["Serveur"]["en_cours"] == 1 and g["Serveur"]["mttr_min"] is None and g["Serveur"]["arret_min"] == 120
    imp = g["Imprimante"]
    assert imp["arret_min"] == 240 and imp["disponibilite_pct"] == round(100 * (1 - 240 / (2 * 30 * 1440)), 2)
    assert imp["mtbf_min"] == round((2 * 30 * 1440 - 240) / 2)
    assert s["global"]["nb_pannes"] == 3 and s["global"]["nb_equipements"] == 3
    # Regroupement par site : le Siège cumule e1 et e3
    par_site = {x["cle"]: x for x in pin.statistiques(eqs, incs, debut, fin, "site")["groupes"]}
    assert par_site["Siège"]["nb_pannes"] == 2 and par_site["Annexe"]["nb_pannes"] == 1


def test_analyse_du_message_et_reconnaissance_de_l_equipement():
    assert pin.analyser_declaration("Bonjour") is None
    assert pin.analyser_declaration("  !Panne PARC-PHL-0001 écran noir")[0] == "PARC-PHL-0001 écran noir"
    assert pin.analyser_declaration("incident: imprimante bloquée")[0] == "imprimante bloquée"
    eqs = [{"id": "a", "numero_inventaire": "PARC-PHL-0001", "numero_serie": "SN-9", "nom_hote": "CAISSE1"},
           {"id": "b", "numero_inventaire": "PARC-PHL-0002"}]
    assert pin.resoudre_equipement(eqs, "parc-phl-0001 écran noir")[0]["id"] == "a"
    assert pin.resoudre_equipement(eqs, "PARC PHL 0002 plus d'encre") == (eqs[1], "plus d'encre")      # écrit avec des espaces
    assert pin.resoudre_equipement(eqs, "sn9 clavier cassé")[0]["id"] == "a"                           # n° de série sans ponctuation
    assert pin.resoudre_equipement(eqs, "caisse1 lente")[0]["id"] == "a"                               # nom d'hôte
    assert pin.resoudre_equipement(eqs, "2 plus d'encre") == (eqs[1], "plus d'encre")                  # numéro court
    assert pin.resoudre_equipement(eqs, "quelque chose ne va pas") == (None, "quelque chose ne va pas")


# ---- Cycle d'une panne par l'API --------------------------------------------------------------------
def test_cycle_declarer_prendre_retablir_et_mttr(env):
    c = env["c"]
    e = equipement(c)
    r = c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Bourrage papier permanent"})
    assert r.status_code == 200, r.text
    inc = r.json()
    assert inc["numero"] == "INC-PHL-2026-0001" and inc["statut"] == "signale" and inc["canal"] == "portail"
    assert etat(env, e["id"]) == "en_panne"
    # Une seule panne ouverte par équipement
    assert c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Encore"}).status_code == 409
    env["avancer"](20)
    assert c.post(f"/api/me/parc/incidents/{inc['id']}/prendre", headers=h("admin")).json()["statut"] == "pris_en_charge"
    assert etat(env, e["id"]) == "en_reparation"
    env["avancer"](100)
    ok = c.post(f"/api/me/parc/incidents/{inc['id']}/retablir", headers=h("admin"), json={})
    assert ok.status_code == 200 and ok.json()["statut"] == "retabli" and ok.json()["duree_min"] == 120 and ok.json()["attente_min"] == 20
    assert etat(env, e["id"]) == "en_service"
    assert c.post(f"/api/me/parc/incidents/{inc['id']}/retablir", headers=h("admin"), json={}).status_code == 409      # déjà clôturée
    s = c.get("/api/me/parc/mttr?jours=730&groupe=equipement", headers=h("admin")).json()
    assert s["global"]["mttr_min"] == 120 and s["global"]["mtta_min"] == 20 and s["global"]["nb_pannes"] == 1
    csv = c.get("/api/me/parc/mttr/export.csv?jours=730&groupe=categorie", headers=h("admin"))
    assert csv.status_code == 200 and "MTTR (min)" in csv.text and "Imprimante" in csv.text
    # Nouvelle panne après rétablissement : numéro suivant
    assert c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Récidive"}).json()["numero"].endswith("0002")
    # L'équipement avec historique de pannes ne se supprime pas
    assert c.delete(f"/api/me/parc/equipements/{e['id']}", headers=h("admin")).status_code == 409


def test_saisie_a_posteriori_reservee_a_l_admin_et_controles(env):
    c = env["c"]
    e = equipement(c)
    quand = (T0 - timedelta(days=2)).isoformat()
    assert c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Panne passée", "signale_le": quand}).status_code == 403
    r = c.post("/api/me/parc/incidents", headers=h("admin"), json={"equipement_id": e["id"], "description": "Panne passée", "signale_le": quand, "canal": "telephone"})
    assert r.status_code == 200 and r.json()["signale_le"].startswith("2026-09-28")
    iid = r.json()["id"]
    # Rétablissement avant le signalement ou dans le futur : refusé
    assert c.post(f"/api/me/parc/incidents/{iid}/retablir", headers=h("admin"), json={"retabli_le": (T0 - timedelta(days=3)).isoformat()}).status_code == 400
    assert c.post(f"/api/me/parc/incidents/{iid}/retablir", headers=h("admin"), json={"retabli_le": "2999-01-01T00:00:00+00:00"}).status_code == 400
    ok = c.post(f"/api/me/parc/incidents/{iid}/retablir", headers=h("admin"), json={"retabli_le": (T0 - timedelta(days=2) + timedelta(hours=3)).isoformat()})
    assert ok.json()["duree_min"] == 180


def test_isolation_entre_clients_et_fonction_activee(env):
    c = env["c"]
    e = equipement(c, "phl")
    inc = c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Panne PHL"}).json()
    assert c.get("/api/me/parc/incidents", headers=h("amy")).json()["pannes"] == []
    assert c.post(f"/api/me/parc/incidents/{inc['id']}/retablir", headers=h("amy"), json={}).status_code == 404
    assert c.post("/api/me/parc/incidents", headers=h("amy"), json={"equipement_id": e["id"], "description": "Intrusion"}).status_code == 404
    assert c.get("/api/me/parc/incidents", headers=h("sans")).status_code == 403
    tout = c.get("/api/me/parc/incidents?statut=ouvertes", headers=h("admin")).json()
    assert [p["numero"] for p in tout["pannes"]] == [inc["numero"]] and tout["pannes"][0]["client_nom"] == "Pharmacie PHL"


def test_intervention_terminee_retablit_la_panne_reliee(env):
    c = env["c"]
    e = equipement(c)
    inc = c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Ne démarre plus"}).json()
    iv = c.post("/api/me/parc/interventions", headers=h("admin"), json={
        "equipement_ids": [e["id"]], "type_intervention": "curative", "debut": "2026-09-30T08:30", "fin": "2026-09-30T09:30", "equipe": ["Issa"],
        "probleme": "Ne démarre plus", "actions": "Changement d'alimentation", "etat_apres": "en_service", "incident_id": inc["id"]})
    assert iv.status_code == 200, iv.text
    p = c.get("/api/me/parc/incidents", headers=h("admin")).json()["pannes"][0]
    assert p["statut"] == "retabli" and p["intervention_ids"] == [iv.json()["id"]]
    assert p["attente_min"] == 30 and p["duree_min"] == 90          # signalée 08:00, prise en charge 08:30, rétablie 09:30
    assert etat(env, e["id"]) == "en_service"


def test_intervention_sans_etat_en_service_laisse_la_panne_ouverte(env):
    c = env["c"]
    e = equipement(c)
    inc = c.post("/api/me/parc/incidents", headers=h("phl"), json={"equipement_id": e["id"], "description": "Écran HS"}).json()
    c.post("/api/me/parc/interventions", headers=h("admin"), json={
        "equipement_ids": [e["id"]], "type_intervention": "curative", "debut": "2026-09-30T08:30", "fin": "2026-09-30T09:30", "equipe": ["Issa"],
        "etat_apres": "en_reparation", "incident_id": inc["id"]})
    p = c.get("/api/me/parc/incidents", headers=h("admin")).json()["pannes"][0]
    assert p["statut"] == "pris_en_charge" and etat(env, e["id"]) == "en_reparation"


# ---- WhatsApp ----------------------------------------------------------------------------------------
def wa(env, digits, texte, notifications=None):
    async def appel():
        r = await pin.traiter_wa(env["db"], digits, texte, slugifier=lambda s: "CLI",
                                 notifier=(lambda s, t: _noter(notifications, s, t)) if notifications is not None else None)
        await asyncio.sleep(0.01)            # laisse partir la notification d'arrière-plan
        return r
    return env["c"].portal.call(appel)


async def _noter(liste, sujet, texte):
    liste.append((sujet, texte))


def test_declaration_par_whatsapp(env):
    c = env["c"]
    e1, e2 = equipement(c), equipement(c, modele="DeskJet")
    assert wa(env, "22670112233", "Bonjour, une question") is None                                  # pas une panne : traitement habituel
    notes = []
    rep = wa(env, "22670112233", f"PANNE {e1['numero_inventaire']} Le papier se coince", notes)
    assert "INC-PHL-2026-0001" in rep and e1["numero_inventaire"] in rep
    assert etat(env, e1["id"]) == "en_panne" and len(notes) == 1 and "WhatsApp" in notes[0][1]
    inc = c.get("/api/me/parc/incidents", headers=h("phl")).json()["pannes"][0]
    assert inc["canal"] == "whatsapp" and inc["signale_par"]["telephone"] == "22670112233" and inc["description"] == "Le papier se coince"
    # Même panne renvoyée : pas de doublon, le numéro existant est rappelé
    rep2 = wa(env, "22670112233", f"panne {e1['numero_inventaire'].lower()} toujours en panne")
    assert "déjà ouverte" in rep2 and "INC-PHL-2026-0001" in rep2
    assert len(c.get("/api/me/parc/incidents", headers=h("phl")).json()["pannes"]) == 1
    # Numéro court de l'inventaire
    assert "INC-PHL-2026-0002" in wa(env, "22670112233", "PANNE 2 plus d'encre")
    assert etat(env, e2["id"]) == "en_panne"


def test_whatsapp_cas_d_erreur(env):
    c = env["c"]
    e = equipement(c)
    assert "pas enregistré" in wa(env, "22600000000", "PANNE PARC-PHL-0001 test panne")             # numéro inconnu
    inconnu = wa(env, "22670112233", "PANNE imprimante du fond ne répond plus")                      # équipement non reconnu : liste ceux du client
    assert "non reconnu" in inconnu and e["numero_inventaire"] in inconnu
    assert "décrivez la panne" in wa(env, "22670112233", f"PANNE {e['numero_inventaire']}")          # description manquante
    assert c.get("/api/me/parc/incidents", headers=h("phl")).json()["pannes"] == []                  # rien d'enregistré
    # Fonction « Parc informatique » désactivée pour le client : refus clair
    env["c"].portal.call(env["db"].users.update_one, {"id": "phl"}, {"$set": {"features": {"parc_informatique": False}}})
    assert "pas activé" in wa(env, "22670112233", f"PANNE {e['numero_inventaire']} écran noir")
    # Un client ne déclare jamais sur le parc d'un autre : son numéro ne voit que ses propres équipements
    env["c"].portal.call(env["db"].users.update_one, {"id": "phl"}, {"$set": {"features": {"parc_informatique": True}}})
    assert "aucun équipement" in wa(env, "22670998877", f"PANNE {e['numero_inventaire']} écran noir")
