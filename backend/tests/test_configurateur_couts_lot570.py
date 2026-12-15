"""Lot 570 — configurateur de coûts de SAWALI : ensembles de 3 scénarios par client, numérotation à la validation,
verrouillage, copie, catégories, graphiques, consultation sans prix de revient, droits (administrateur et superviseur cloisonné). MongoDB simulé (mongomock_motor).
Lancer : cd backend && MONGO_URL=mongodb://localhost:1 DB_NAME=test python -m pytest tests/test_configurateur_couts_lot570.py -q
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "sawali_test_lot570")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
from routes import configurateur_couts as cc  # noqa: E402

ADMIN = {"id": "u-admin", "email": "admin@sawalismartsystems.com", "role": "admin"}
SUPERVISEUR = {"id": "c1", "email": "c1@test.bf", "role": "superviseur"}        # compte principal de la Clinique Yennenga
BASE = "/api/admin/configurateur-couts"
ANNEE = datetime.now(timezone.utc).year
# Deux lignes : un investissement compté par agent, un abonnement mensuel fixe
LIGNES = [{"categorie": "Matériel", "intitule": "Scanner", "quantite": 1, "prix_revient": 300000, "periodicite": "unique", "base": "agent"},
          {"categorie": "Hébergement", "intitule": "Serveur", "quantite": 2, "prix_revient": 10000, "periodicite": "mensuel", "base": "fixe"}]
CORPS = {"nom": "Essentiel", "marge": 20, "mois": 12, "agents": 3, "clients": 60, "pieces": 3000, "lignes": LIGNES}


@pytest.fixture()
def base(monkeypatch):
    """Base vide à chaque test, avec deux clients (dont un compte rattaché, qui ne doit pas être proposé)."""
    b = mongomock_motor.AsyncMongoMockClient()[f"lot570_{time.time_ns()}"]
    monkeypatch.setattr(cc, "db", b)
    monkeypatch.setattr(cc, "_index_prets", True)
    import asyncio
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(b.users.insert_many([
        {"id": "c1", "email": "c1@test.bf", "role": "superviseur", "company": "Clinique Yennenga", "client_code": "YENNENGA"},
        {"id": "c2", "email": "c2@test.bf", "role": "client", "company": "Pharmacie du Centre-Ville & Fils"},
        {"id": "c3", "email": "c3@test.bf", "role": "client", "company": "Rattaché", "parent_client_id": "c1"},
        {**ADMIN, "company": "SAWALI"}]))
    return b


@pytest.fixture()
def client(base):
    app = FastAPI()
    app.include_router(cc.router, prefix="/api")
    qui = {"compte": ADMIN}                                  # compte connecté, changé par un test avec client.qui
    app.dependency_overrides[auth.get_current_user] = lambda: qui["compte"]
    c = TestClient(app)
    c.qui = qui
    return c


def _nouvel(client, client_id="interne"):
    r = client.post(f"{BASE}/ensembles", json={"client_id": client_id})
    assert r.status_code == 200, r.text
    return r.json()["ensemble"]["id"]


# ───────────────────────── Fonctions pures ─────────────────────────

def test_formule_du_proprietaire():
    """Coût = Prix de revient × (1 + marge / 100), arrondi au franc."""
    assert cc.cout(300000, 20) == 360000 and cc.cout(15, 10) == 17 and cc.cout(None, None) == 0


def test_numerotation_demandee_par_le_proprietaire():
    """2026SCNR-SAWALI2S-001A / B / C ; le code d'un client vient de son code, sinon de sa raison sociale."""
    ens = {"numero": cc.numero_ensemble(2026, cc.code_du_client(None), 1)}
    assert [cc.numero_scenario(ens, n) for n in (1, 2, 3)] == ["2026SCNR-SAWALI2S-001A", "2026SCNR-SAWALI2S-001B", "2026SCNR-SAWALI2S-001C"]
    assert cc.numero_scenario({"numero": ""}, 1) == ""                                   # brouillon : pas de numéro
    assert cc.code_du_client({"client_code": "yen-nenga"}) == "YENNENGA"
    assert cc.code_du_client({"company": "Pharmacie du Centre-Ville & Fils"}) == "PHARMACIEDUC"
    assert cc.code_du_client({"company": "***"}) == "CLIENT"


def test_calcul_quantites_par_agent_et_totaux():
    r = cc.calculer({**CORPS})
    assert r["sections"][0]["lignes"][0]["total"] == 3 * 360000                           # 1 scanner PAR agent × 3 agents
    assert r["global"] == {"initial": 1_080_000, "mensuel": 24_000, "recurrent": 288_000, "total": 1_368_000, "total_revient": 1_140_000}


# ───────────────────────── Ensembles ─────────────────────────

def test_nouvel_ensemble_cree_toujours_trois_scenarios_vides(client):
    r = client.post(f"{BASE}/ensembles", json={"client_id": "c1"}).json()
    assert r["ensemble"]["statut"] == "brouillon" and r["ensemble"]["numero"] == "" and r["ensemble"]["client_nom"] == "Clinique Yennenga"
    assert [s["nom"] for s in r["scenarios"]] == ["Scénario A", "Scénario B", "Scénario C"]
    for n in (1, 2, 3):
        vue = client.get(BASE, params={"ensemble": r["ensemble"]["id"], "scenario": n}).json()
        assert vue["configuration"]["lignes"] == [] and vue["calcul"]["global"]["total"] == 0
    assert client.post(f"{BASE}/ensembles", json={"client_id": "inconnu"}).status_code == 404


def test_valider_numerote_et_verrouille(client):
    ens = _nouvel(client)
    assert client.post(f"{BASE}/ensembles/{ens}/valider").status_code == 400             # trois scénarios vides : refus
    assert client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS).status_code == 200
    r = client.post(f"{BASE}/ensembles/{ens}/valider").json()
    assert r["ensemble"]["statut"] == "valide" and r["ensemble"]["numero"] == f"{ANNEE}SCNR-SAWALI2S-001"
    assert [s["numero_devis"] for s in r["scenarios"]] == [f"{ANNEE}SCNR-SAWALI2S-001{x}" for x in "ABC"]
    # Verrouillé : plus aucune écriture, ni seconde validation, ni suppression
    assert client.post(f"{BASE}/ensembles/{ens}/valider").status_code == 409
    assert client.put(BASE, params={"ensemble": ens, "scenario": 2}, json=CORPS).status_code == 409
    assert client.put(f"{BASE}/hypotheses", params={"ensemble": ens}, json={"mois": 6, "agents": 1, "clients": 0, "pieces": 0}).status_code == 409
    assert client.post(f"{BASE}/copier", params={"ensemble": ens, "source": 1, "cible": 2}).status_code == 409
    assert client.post(f"{BASE}/reinitialiser", params={"ensemble": ens, "scenario": 1}).status_code == 409
    assert client.delete(f"{BASE}/ensembles/{ens}").status_code == 409
    assert client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["nom"] == "Essentiel"


def test_numero_au_code_de_la_societe_emettrice(client):
    """Lot 573 : le numéro porte le code de la société ÉMETTRICE, quel que soit le client destinataire ; le compteur
    suit ce code. L'administrateur émet pour SAWALI (SAWALI2S), le superviseur pour son entreprise (YENNENGA)."""
    def valider_pour(client_id):
        ens = _nouvel(client, client_id)
        client.put(BASE, params={"ensemble": ens, "scenario": 3}, json=CORPS)
        return client.post(f"{BASE}/ensembles/{ens}/valider").json()["ensemble"]["numero"]
    assert [valider_pour(c) for c in ("interne", "c1", "c2")] == [f"{ANNEE}SCNR-SAWALI2S-00{n}" for n in (1, 2, 3)]
    client.qui["compte"] = SUPERVISEUR
    assert [valider_pour(c) for c in ("c2", "c1")] == [f"{ANNEE}SCNR-YENNENGA-001", f"{ANNEE}SCNR-YENNENGA-002"]


def test_liste_des_ensembles_et_suppression_d_un_brouillon(client):
    a, b = _nouvel(client, "c1"), _nouvel(client, "c1")
    _nouvel(client)                                                                       # ensemble d'un autre « client »
    assert {e["id"] for e in client.get(f"{BASE}/ensembles", params={"client_id": "c1"}).json()["ensembles"]} == {a, b}
    assert client.delete(f"{BASE}/ensembles/{a}").json() == {"ok": True}
    assert [e["id"] for e in client.get(f"{BASE}/ensembles", params={"client_id": "c1"}).json()["ensembles"]] == [b]
    assert client.get(BASE, params={"ensemble": a}).status_code == 404


def test_liste_des_clients(client):
    """SAWALI (interne) d'abord, puis les comptes principaux par nom ; ni compte rattaché ni super-administrateur."""
    liste = client.get(f"{BASE}/clients").json()["clients"]
    assert [c["id"] for c in liste] == ["interne", "c1", "c2"]
    assert liste[0]["code"] == "SAWALI2S" and liste[1]["code"] == "YENNENGA"


# ───────────────────────── Scénarios ─────────────────────────

def test_enregistrer_un_scenario_ne_touche_pas_les_autres(client):
    ens = _nouvel(client)
    r = client.put(BASE, params={"ensemble": ens, "scenario": 2}, json=CORPS).json()
    assert r["calcul"]["global"]["total"] == 1_368_000 and r["scenarios"][1]["nom"] == "Essentiel"
    assert all(x["id"] for x in r["configuration"]["lignes"])
    assert client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["lignes"] == []
    mauvais = {**CORPS, "lignes": [{**LIGNES[0], "periodicite": "annuel"}]}
    assert client.put(BASE, params={"ensemble": ens, "scenario": 2}, json=mauvais).status_code == 400
    assert client.get(BASE, params={"ensemble": ens, "scenario": 4}).status_code == 422


def test_copier_entre_scenarios(client):
    """A vers C : marge, durée, hypothèses et lignes recopiées ; la cible garde son nom ; la source ne bouge pas."""
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    assert client.post(f"{BASE}/copier", params={"ensemble": ens, "source": 1, "cible": 1}).status_code == 400
    r = client.post(f"{BASE}/copier", params={"ensemble": ens, "source": 1, "cible": 3})
    assert r.status_code == 200 and [s["nom"] for s in r.json()["scenarios"]] == ["Essentiel", "Scénario B", "Scénario C"]
    a, c = (client.get(BASE, params={"ensemble": ens, "scenario": n}).json() for n in (1, 3))
    assert c["calcul"] == a["calcul"] and c["configuration"]["lignes"] == a["configuration"]["lignes"]


def test_vider_un_scenario_garde_son_nom(client):
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    r = client.post(f"{BASE}/reinitialiser", params={"ensemble": ens, "scenario": 1}).json()
    assert r["configuration"]["lignes"] == [] and r["configuration"]["nom"] == "Essentiel" and r["configuration"]["marge"] == 0


def test_consultation_sans_prix_de_revient_ni_marge(client):
    """La vue de consultation ne transporte ni prix de revient, ni marge, ni coût unitaire ; la simulation n'enregistre rien."""
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    r = client.get(BASE, params={"ensemble": ens, "scenario": 1, "vue": "consultation", "agents": 5})
    texte = r.text
    assert r.json()["acces"] == "consultation" and r.json()["calcul"]["global"]["initial"] == 5 * 360000
    for interdit in ("prix_revient", "marge", "total_revient", '"cout"'):
        assert interdit not in texte
    assert client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["agents"] == 3
    h = client.put(f"{BASE}/hypotheses", params={"ensemble": ens, "scenario": 1}, json={"mois": 6, "agents": 2, "clients": 10, "pieces": 500})
    assert h.status_code == 200 and h.json()["calcul"]["global"]["total"] == 2 * 360000 + 6 * 24000
    assert len(client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["lignes"]) == 2


# ───────────────────────── Catégories, graphiques, impression ─────────────────────────

def test_categories_communes(client):
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    assert client.post(f"{BASE}/categories", json={"nom": "Formation"}).status_code == 200
    assert client.post(f"{BASE}/categories", params={"societe": "c2"}, json={"nom": "Autre société"}).status_code == 200   # liste d'une AUTRE société
    assert client.post(f"{BASE}/categories", json={"nom": "formation "}).status_code == 409
    noms = {c["nom"]: c["lignes"] for c in client.get(BASE, params={"ensemble": ens}).json()["categories"]}
    assert noms == {"Formation": 0, "Hébergement": 1, "Matériel": 1}
    assert client.delete(f"{BASE}/categories", params={"nom": "Matériel"}).status_code == 409       # portée par une ligne
    assert client.delete(f"{BASE}/categories", params={"nom": "Formation"}).status_code == 200
    r = client.put(f"{BASE}/categories", json={"ancien": "Matériel", "nom": "Équipement"})
    assert r.status_code == 200 and "Équipement" in [c["nom"] for c in r.json()["categories"]]
    lignes = client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["lignes"]
    assert sorted(x["categorie"] for x in lignes) == ["Hébergement", "Équipement"]
    assert client.put(f"{BASE}/categories", json={"ancien": "Inconnue", "nom": "X"}).status_code == 404


def test_renommer_une_categorie_ne_touche_pas_un_devis_valide(client):
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    client.post(f"{BASE}/ensembles/{ens}/valider")
    client.put(f"{BASE}/categories", json={"ancien": "Matériel", "nom": "Équipement"})
    lignes = client.get(BASE, params={"ensemble": ens, "scenario": 1}).json()["configuration"]["lignes"]
    assert "Matériel" in [x["categorie"] for x in lignes]


def test_graphique_des_trois_scenarios(client):
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 2}, json=CORPS)
    r = client.get(f"{BASE}/graphique", params={"ensemble": ens})
    s = r.json()["scenarios"]
    assert [x["numero"] for x in s] == [1, 2, 3] and s[0]["total"] == 0
    assert {k: s[1][k] for k in ("initial", "mensuel", "recurrent", "total", "mois")} == {"initial": 1_080_000, "mensuel": 24_000, "recurrent": 288_000, "total": 1_368_000, "mois": 12}
    assert "prix_revient" not in r.text and "marge" not in r.text


def test_page_a_imprimer(client):
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    brouillon = client.get(f"{BASE}/page", params={"ensemble": ens, "scenario": 1}).text
    assert "Brouillon (non numéroté)" in brouillon and "Prix de revient" in brouillon
    client.post(f"{BASE}/ensembles/{ens}/valider")
    page = client.get(f"{BASE}/page", params={"ensemble": ens, "scenario": 1, "version": "client"})
    assert page.headers["content-type"].startswith("text/html")
    assert f"{ANNEE}SCNR-SAWALI2S-001A" in page.text and "Prix de revient" not in page.text and "1 368 000" in page.text
    total = client.get(f"{BASE}/page", params={"ensemble": ens, "scenario": 1, "version": "total"}).text
    assert "<th class='n'>Coût</th>" not in total
    assert client.get(f"{BASE}/page", params={"ensemble": ens, "version": "x"}).status_code == 400


def test_superviseur_choisit_le_client_mais_ne_voit_que_sa_societe(client):
    """Lot 573 : le superviseur choisit le client DESTINATAIRE dans toute la liste, mais ne voit que les ensembles,
    prix de revient, marges et catégories émis par SA société."""
    interne, admin_c2 = _nouvel(client), _nouvel(client, "c2")                # émis par SAWALI (administrateur)
    client.put(BASE, params={"ensemble": admin_c2, "scenario": 1}, json=CORPS)
    client.qui["compte"] = SUPERVISEUR
    # Même liste de clients que les Suivis, sans « SAWALI (interne) »
    assert [c["id"] for c in client.get(f"{BASE}/clients").json()["clients"]] == ["c1", "c2"]
    assert client.post(f"{BASE}/ensembles", json={}).status_code == 400       # il doit choisir un client
    # Il crée un ensemble DESTINÉ à c2, émis par sa société (c1)
    r = client.post(f"{BASE}/ensembles", json={"client_id": "c2"}).json()["ensemble"]
    assert (r["client_id"], r["client_nom"], r["societe_id"]) == ("c2", "Pharmacie du Centre-Ville & Fils", "c1")
    sien = r["id"]
    # Pour le client c2, il ne voit que le sien — pas celui que l'administrateur a émis pour le même client
    assert [e["id"] for e in client.get(f"{BASE}/ensembles", params={"client_id": "c2"}).json()["ensembles"]] == [sien]
    for ens in (interne, admin_c2):
        assert client.get(BASE, params={"ensemble": ens}).status_code == 404
        assert client.put(BASE, params={"ensemble": ens}, json=CORPS).status_code == 404
        assert client.post(f"{BASE}/ensembles/{ens}/valider").status_code == 404
        assert client.get(f"{BASE}/graphique", params={"ensemble": ens}).status_code == 404
        assert client.get(f"{BASE}/page", params={"ensemble": ens}).status_code == 404
        assert client.delete(f"{BASE}/ensembles/{ens}").status_code == 404
    # Ses catégories sont celles de SA société, même s'il en demande une autre
    assert client.get(BASE, params={"ensemble": sien}).json()["categories"] == []
    client.put(BASE, params={"ensemble": sien, "scenario": 1}, json=CORPS)
    assert client.post(f"{BASE}/categories", params={"societe": "interne"}, json={"nom": "Transport"}).status_code == 200
    assert [c["nom"] for c in client.get(BASE, params={"ensemble": sien}).json()["categories"]] == ["Hébergement", "Matériel", "Transport"]
    # L'administrateur voit tout : les deux ensembles destinés à c2, et ses catégories n'ont pas reçu « Transport »
    client.qui["compte"] = ADMIN
    assert {e["id"] for e in client.get(f"{BASE}/ensembles", params={"client_id": "c2"}).json()["ensembles"]} == {sien, admin_c2}
    assert "Transport" not in [c["nom"] for c in client.get(BASE, params={"ensemble": admin_c2}).json()["categories"]]
    assert "Transport" in [c["nom"] for c in client.get(BASE, params={"ensemble": sien}).json()["categories"]]


def test_refuse_aux_autres_comptes(client):
    """Administrateur et superviseur seulement : un client simple ou un modérateur reçoit 403 sur chaque route."""
    ens = _nouvel(client)
    for role in ("client", "moderateur", "apprenant"):
        client.qui["compte"] = {"id": "x", "email": "x@test.bf", "role": role}
        assert client.get(f"{BASE}/clients").status_code == 403
        assert client.get(BASE, params={"ensemble": ens}).status_code == 403
        assert client.post(f"{BASE}/ensembles", json={}).status_code == 403
    for route in cc.router.routes:
        assert cc.acces in [d.call for d in route.dependant.dependencies], route.path


# ───────────────────────── Lot 574 — export et import ─────────────────────────

# Fichier tel qu'ALBARKA l'exporte (même format) : 1 scénario, 2 éléments, 2 catégories
FICHIER_ALBARKA = {"format": "configurateur-couts", "version": 1, "origine": "ALBARKA", "categories": ["Connexion", "Matériel de terrain"],
                   "scenarios": [{"numero": 1, "nom": "Scénario 1", "marge": 25, "mois": 24, "agents": 3, "clients": 60, "pieces": 3000, "lignes": [
                       {"categorie": "Matériel de terrain", "intitule": "Scanner", "quantite": 9, "prix_revient": 1, "periodicite": "unique", "base": "agent"},
                       {"categorie": "Connexion", "intitule": "Forfait Internet mobile", "quantite": 1, "prix_revient": 15000, "periodicite": "mensuel", "base": "agent"}]}]}


def test_export_puis_import_d_une_plateforme_a_l_autre(client):
    """L'export donne catégories, éléments et coûts ; à l'import, un intitulé déjà présent est MIS À JOUR (intitulé gardé,
    autres champs repris du fichier), un élément nouveau est ajouté ; un scénario vide reprend aussi marge et durée du fichier."""
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    export = client.get(f"{BASE}/export", params={"ensemble": ens})
    assert export.status_code == 200 and "attachment" in export.headers["content-disposition"]
    fichier = export.json()
    assert fichier["format"] == "configurateur-couts" and fichier["origine"] == "SAWALI" and len(fichier["scenarios"]) == 3
    assert set(fichier["scenarios"][0]["lignes"][0]) == {"categorie", "intitule", "quantite", "prix_revient", "periodicite", "base"}
    assert fichier["categories"] == ["Hébergement", "Matériel"]
    # Import du fichier d'ALBARKA dans le scénario A déjà rempli : « Scanner » existe → mis à jour ; le forfait est ajouté
    r = client.post(f"{BASE}/import", params={"ensemble": ens}, json=FICHIER_ALBARKA)
    assert r.status_code == 200, r.text
    assert r.json()["import"] == {"ajoutees": 1, "mises_a_jour": 1, "inchangees": 0, "categories": 2}
    config = r.json()["configuration"]
    scanner = next(x for x in config["lignes"] if x["intitule"] == "Scanner")
    assert (scanner["categorie"], scanner["quantite"], scanner["prix_revient"]) == ("Matériel de terrain", 9, 1)
    assert len(config["lignes"]) == len(LIGNES) + 1 and config["marge"] == 20 and config["mois"] == 12     # réglages conservés
    assert {"Connexion", "Matériel de terrain"} <= {c["nom"] for c in r.json()["categories"]}
    # Second import identique : plus rien à ajouter
    assert client.post(f"{BASE}/import", params={"ensemble": ens}, json=FICHIER_ALBARKA).json()["import"] == {"ajoutees": 0, "mises_a_jour": 0, "inchangees": 2, "categories": 0}
    # Ensemble neuf (3 scénarios vides) : le scénario A reprend lignes, marge, durée et hypothèses du fichier
    neuf = _nouvel(client)
    config = client.post(f"{BASE}/import", params={"ensemble": neuf}, json=FICHIER_ALBARKA).json()["configuration"]
    assert (len(config["lignes"]), config["marge"], config["mois"], config["agents"], config["pieces"]) == (2, 25, 24, 3, 3000)
    # Le fichier exporté de SAWALI se réimporte tel quel dans un autre ensemble
    autre = _nouvel(client)
    assert client.post(f"{BASE}/import", params={"ensemble": autre}, json=client.get(f"{BASE}/export", params={"ensemble": ens}).json()).json()["import"]["ajoutees"] == len(LIGNES) + 1


def test_import_refuse_ensemble_valide_fichier_etranger_et_autre_societe(client):
    """Un devis validé ne reçoit plus rien (409) mais s'exporte ; fichier inconnu refusé (422) ; le superviseur
    n'exporte ni n'importe dans un ensemble émis par une autre société (404)."""
    ens = _nouvel(client)
    client.put(BASE, params={"ensemble": ens, "scenario": 1}, json=CORPS)
    assert client.post(f"{BASE}/import", params={"ensemble": ens}, json={"format": "autre"}).status_code == 422
    mauvais = {**FICHIER_ALBARKA, "scenarios": [{"numero": 1, "lignes": [{"categorie": "X", "intitule": "Y", "periodicite": "annuel"}]}]}
    assert client.post(f"{BASE}/import", params={"ensemble": ens}, json=mauvais).status_code == 422
    client.post(f"{BASE}/ensembles/{ens}/valider")
    assert client.post(f"{BASE}/import", params={"ensemble": ens}, json=FICHIER_ALBARKA).status_code == 409
    assert client.get(f"{BASE}/export", params={"ensemble": ens}).status_code == 200
    client.qui["compte"] = SUPERVISEUR
    assert client.get(f"{BASE}/export", params={"ensemble": ens}).status_code == 404
    assert client.post(f"{BASE}/import", params={"ensemble": ens}, json=FICHIER_ALBARKA).status_code == 404
    # Dans SON ensemble, l'import alimente les catégories de SA société seulement
    sien = client.post(f"{BASE}/ensembles", json={"client_id": "c2"}).json()["ensemble"]["id"]
    assert client.post(f"{BASE}/import", params={"ensemble": sien}, json=FICHIER_ALBARKA).json()["import"]["ajoutees"] == 2
    client.qui["compte"] = ADMIN
    assert "Connexion" not in [c["nom"] for c in client.get(BASE, params={"ensemble": ens}).json()["categories"]]
