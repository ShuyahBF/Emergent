"""Lot 565 : message des appelants WhatsApp refusés, réglé dans l'application Concentration (téléphone source)."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

import consignes_liluvine as cl  # noqa: E402
import routes.appels_wa as aw  # noqa: E402
import routes.transactions_sms as ts  # noqa: E402


def lancer(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_nettoyage_et_minimum():
    assert ts.nettoyer_message_appelants("  Bonjour   à   tous  ") == "Bonjour à tous"
    with pytest.raises(ValueError):
        ts.nettoyer_message_appelants("ok")
    assert len(ts.nettoyer_message_appelants("a" * 900)) == 600


def test_message_le_plus_recent_gagne():
    db = mongomock_motor.AsyncMongoMockClient()["sawali_lot565"]
    assert lancer(ts.message_appelants_du_telephone(db)) == ""
    lancer(db.settings.insert_one({"_id": ts.PREFIXE_CONFIG, "sources": [
        {"id": "a", "message_appelants": "Ancien message", "message_appelants_le": "2026-12-01T10:00:00"},
        {"id": "b", "message_appelants": "Message récent", "message_appelants_le": "2026-12-13T10:00:00"},
        {"id": "c", "message_appelants": "", "message_appelants_le": "2026-12-14T10:00:00"}]}))
    assert lancer(ts.message_appelants_du_telephone(db)) == "Message récent"


def test_la_reponse_utilise_le_message_de_l_application():
    db = mongomock_motor.AsyncMongoMockClient()["sawali_lot565b"]
    lancer(db.wa_appels.insert_one({"id": "A1", "telephone": "22670000001"}))
    lancer(db.settings.insert_one({"_id": ts.PREFIXE_CONFIG, "sources": [{"id": "a", "message_appelants": "Message de l'application", "message_appelants_le": "2026-12-13T10:00:00"}]}))

    async def prep():
        toutes = await cl.charger(db)
        toutes.append({"id": "c1", "statut": "active", "concentration": True, "texte_reponse": "Texte de SAWALI", "tenants": [],
                       **cl.proposition_concentration("Texte de SAWALI", heures=2)})
        await cl._enregistrer(db, toutes)
    lancer(prep())
    envoyes = []

    async def envoyeur(tel, texte):
        envoyes.append(texte)
        return {"ok": True}
    assert lancer(aw.repondre_a_l_appelant(db, "A1", "22670000001", None, envoyeur)) == "envoyee"
    assert envoyes == ["Message de l'application"]
