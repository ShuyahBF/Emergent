"""Lot 670 — (1) client qui a déjà un ticket ouvert : la bulle demande quoi faire avant d'écrire, la demande rattachée est gardée,
et le personnel peut créer un second ticket ; (2) les lectures de Loois Mobile ont leur propre quota horaire, par téléphone."""
from __future__ import annotations

import asyncio
import importlib
import os
import time

import pytest
from fastapi import APIRouter, HTTPException

mongomock_motor = pytest.importorskip("mongomock_motor")

# Réglages factices pour charger l'application sans vraie base (aucune connexion n'est ouverte par les tests)
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_lot670")
os.environ.setdefault("JWT_SECRET", "x")

import tickets_clients as tc
from routes import loois_sql_distant as sd


async def _charger():
    """L'application se charge dans une boucle active (certaines tâches de démarrage l'exigent)."""
    return importlib.import_module("server")


_boucle_import = asyncio.new_event_loop()
server = _boucle_import.run_until_complete(_charger())

PERSONNEL = {"id": "u-admin", "role": "admin", "email": "a@x.bf", "full_name": "BADINI Awa"}


@pytest.fixture()
def env(monkeypatch):
    b = mongomock_motor.AsyncMongoMockClient()[f"lot670_{time.time_ns()}"]
    monkeypatch.setattr(server, "db", b)
    monkeypatch.setattr(tc, "db", b)
    boucle = asyncio.new_event_loop()
    run = boucle.run_until_complete
    run(b.users.insert_one({"id": "pharma", "role": "client", "company": "Pharmacie Lot", "client_code": "PLOT", "account_status": "active"}))
    run(b.support_tickets.insert_one({"id": "t1", "number": "PLOT-2026-0001", "client_id": "pharma", "motif": "BLOCAGE", "status": "open",
                                      "opened_at": "2026-12-25T02:03:00+00:00", "archived_at": None, "notes": "déjà là"}))
    yield b, run
    boucle.close()


def _demande(choix):
    return server.QuickTicketPayload(client_id="pharma", reason="imprimante", notes="ne sort rien", contact_name="Awa", si_ouvert=choix,
                                     notifier_contact=False, notifier_responsable=False)


def test_demander_ne_cree_et_n_ecrit_rien(env):
    b, run = env
    r = run(server.me_create_ticket_quick(_demande("demander"), PERSONNEL))
    assert r["deja_ouvert"] is True and r["peut_creer_nouveau"] is True and r["ticket"]["number"] == "PLOT-2026-0001"
    assert run(b.support_tickets.count_documents({})) == 1
    assert run(b.support_tickets.find_one({"id": "t1"}))["notes"] == "déjà là"
    assert run(b.directory_contacts.count_documents({})) == 0


def test_rattacher_garde_le_motif_et_les_notes(env):
    b, run = env
    r = run(server.me_create_ticket_quick(_demande("rattacher"), PERSONNEL))
    notes = run(b.support_tickets.find_one({"id": "t1"}))["notes"]
    assert r["rattache"] is True and run(b.support_tickets.count_documents({})) == 1
    assert notes.startswith("déjà là\n") and "IMPRIMANTE — NE SORT RIEN" in notes


def test_nouveau_cree_un_second_ticket_pour_le_personnel_seulement(env):
    b, run = env
    client = {"id": "pharma", "role": "client", "email": "p@x.bf"}
    r = run(server.me_create_ticket_quick(_demande("nouveau"), client))          # un compte client ne force pas
    assert r["rattache"] is True and run(b.support_tickets.count_documents({})) == 1
    r = run(server.me_create_ticket_quick(_demande("nouveau"), PERSONNEL))
    assert not r.get("rattache") and run(b.support_tickets.count_documents({})) == 2


def test_les_lectures_mobiles_ont_leur_propre_quota(monkeypatch):
    monkeypatch.setattr(sd, "CREATIONS_PAR_HEURE", 2)
    monkeypatch.setattr(sd, "LECTURES_MOBILE_PAR_HEURE", 4)
    db = mongomock_motor.AsyncMongoMockClient()[f"lot670_sql_{time.time_ns()}"]

    async def identifier(_db, _cle):
        return None

    sd.setup_loois_sql_distant_routes(db=db, api=APIRouter(prefix="/api"), identifier_cle=identifier)
    creer = sd.INTERNE["creer"]
    lecture = {"client": "PHL", "sql": "SELECT Référence FROM VenteClinique"}
    boucle = asyncio.new_event_loop()
    run = boucle.run_until_complete

    def refusee(corps, auteur):
        with pytest.raises(HTTPException) as e:
            run(creer(corps, "1.2.3.4", auteur))
        assert e.value.status_code == 429

    for _ in range(4):
        run(creer(lecture, "1.2.3.4", "Android tel-1"))
    refusee(lecture, "Android tel-1")                          # le quota du téléphone est atteint
    run(creer(lecture, "1.2.3.4", "Android tel-2"))            # un autre téléphone a le sien
    run(creer(lecture, "1.2.3.4", ""))                         # Loois : le quota commun n'a pas été entamé
    run(creer(lecture, "1.2.3.4", ""))
    refusee(lecture, "")
    boucle.close()
