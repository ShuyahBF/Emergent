"""Lot 632 — chaque nouveau ticket est gardé, une seule fois par contact et par jour, avec son canal."""
import asyncio
from datetime import datetime

import pytest

mongomock_motor = pytest.importorskip("mongomock_motor")
import tickets_attente as ta  # noqa: E402

JOUR = datetime(2026, 12, 27, 9, 0)


def test_tickets_gardes():
    async def scenario():
        db = mongomock_motor.AsyncMongoMockClient()["t"]
        a = await ta.ticket_du_contact(db, "22670000001", "", JOUR, lambda: 3)
        await ta.ticket_du_contact(db, "22670000001", "", JOUR.replace(hour=15), lambda: 3, canal="appel")   # même jour : pas de doublon
        await ta.ticket_du_contact(db, "22670000002", "", JOUR, lambda: 1, canal="appel")
        lignes = await db.tickets_attente.find({}, {"_id": 0}).to_list(10)
        assert [(x["numero"], x["canal"], x["rappele"]) for x in lignes] == [(a, "message", False), ("#LLV-SAWALI-202604", "appel", False)]
        assert lignes[0]["donne_le"] == "2026-12-27T09:00:00" and lignes[0]["telephone"] == "22670000001"
    asyncio.run(scenario())
