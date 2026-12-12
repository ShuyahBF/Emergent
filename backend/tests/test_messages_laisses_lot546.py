"""Lot 546 — messages laissés pendant une consigne : stockage, statut, réglages de l'agenda, événement et inscription (Google simulé)."""
import asyncio
from datetime import datetime

import mongomock_motor
import pytest

import messages_laisses as ml


def _db():
    return mongomock_motor.AsyncMongoMockClient()["t546"]


def test_enregistrer_lister_marquer():
    async def scenario():
        db = _db()
        d = await ml.enregistrer(db, session_id="s1", tenant="c1", telephone="+226 07 33 23 13", nom="Diaboido", message="  Je voudrais parler à Mr OUOBA  ", consigne_id="x")
        assert d["telephone"] == "226073323 13".replace(" ", "") and d["message"] == "Je voudrais parler à Mr OUOBA" and d["statut"] == "a_traiter"
        assert await ml.enregistrer(db, session_id="s1", tenant="", telephone="1", nom="", message="   ") == {}          # message vide ignoré
        liste = await ml.lister(db)
        assert len(liste) == 1 and liste[0]["id"] == d["id"]
        m = await ml.marquer(db, d["id"], True, "BADINI Awa")
        assert m["statut"] == "traite" and m["traite_par"] == "BADINI Awa"
        assert (await ml.marquer(db, d["id"], False, "x"))["statut"] == "a_traiter"
        assert await ml.marquer(db, "inconnu", True, "x") is None
    asyncio.run(scenario())


def test_reglages_par_defaut_et_validation():
    async def scenario():
        db = _db()
        assert await ml.lire_reglages(db) == {"agenda_actif": True, "calendrier": "sup.alphasofti@gmail.com"}
        r = await ml.ecrire_reglages(db, False, "  Autre.Agenda@Gmail.com ")
        assert r == {"agenda_actif": False, "calendrier": "autre.agenda@gmail.com"} and await ml.lire_reglages(db) == r
        with pytest.raises(ValueError):
            await ml.ecrire_reglages(db, True, "pas une adresse")
    asyncio.run(scenario())


def test_evenement_a_l_heure_de_reprise_sinon_demain_8h():
    doc = {"nom": "Diaboido", "telephone": "22607332313", "message": "Bonjour", "cree_le": "2026-12-12T13:59:00"}
    now = datetime(2026, 12, 12, 14, 0)
    e = ml.evenement(doc, datetime(2026, 12, 14, 8, 0), now)
    assert e["debut"] == "2026-12-14T08:00:00" and e["fin"] == "2026-12-14T08:30:00" and "Diaboido" in e["titre"] and "+22607332313" in e["description"]
    assert ml.evenement(doc, datetime(2026, 12, 1, 8, 0), now)["debut"] == "2026-12-13T08:00:00"      # reprise passée : demain 08:00
    assert ml.evenement(doc, None, now)["debut"] == "2026-12-13T08:00:00"


def test_vers_agenda_ok_echec_desactive():
    async def scenario():
        db = _db()
        d = await ml.enregistrer(db, session_id="s", tenant="", telephone="22600000000", nom="A", message="m")
        appels = []

        async def bon(titre, desc, debut, fin, calendar_id=None):
            appels.append(calendar_id)
            return "evt1"

        async def mauvais(titre, desc, debut, fin, calendar_id=None):
            return None
        assert (await ml.vers_agenda(db, d, datetime(2030, 1, 1, 8, 0), bon))["etat"] == "ok" and appels == ["sup.alphasofti@gmail.com"]
        assert (await ml.vers_agenda(db, d, None, mauvais))["etat"] == "echec"
        assert (await db[ml.COLLECTION].find_one({"id": d["id"]}))["agenda"]["etat"] == "echec"
        await ml.ecrire_reglages(db, False, "sup.alphasofti@gmail.com")
        appels.clear()
        assert (await ml.vers_agenda(db, d, None, bon))["etat"] == "desactive" and appels == []        # désactivé : aucun appel à Google
    asyncio.run(scenario())


def test_liste_filtree_par_consigne_lot547():
    """Lot 547 : le suivi d'une consigne ne montre que ses messages, du plus récent au plus ancien."""
    async def scenario():
        db = _db()
        a = await ml.enregistrer(db, session_id="s", tenant="", telephone="1", nom="A", message="premier", consigne_id="c1")
        await db[ml.COLLECTION].update_one({"id": a["id"]}, {"$set": {"cree_le": "2026-12-12T10:00:00"}})
        b = await ml.enregistrer(db, session_id="s", tenant="", telephone="2", nom="B", message="second", consigne_id="c1")
        await db[ml.COLLECTION].update_one({"id": b["id"]}, {"$set": {"cree_le": "2026-12-12T11:00:00"}})
        await ml.enregistrer(db, session_id="s", tenant="", telephone="3", nom="C", message="autre", consigne_id="c2")
        assert [m["message"] for m in await ml.lister(db, consigne_id="c1")] == ["second", "premier"]
        assert len(await ml.lister(db)) == 3 and await ml.lister(db, consigne_id="inconnue") == []
    asyncio.run(scenario())
