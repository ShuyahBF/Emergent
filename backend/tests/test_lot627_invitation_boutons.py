"""Lot 627 — invitation à 2 boutons : envoi par modèle, puis clic « Accepter » rattaché au bon numéro.
Lancer : cd backend && python -m pytest tests/test_lot627_invitation_boutons.py -q
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routes import invitation_suivi, liluvine_relais  # noqa: E402
from routes.liluvine_send_webhook import attach_liluvine_send_webhook_routes  # noqa: E402


def test_envoi_de_l_invitation_avec_les_deux_boutons():
    db = mongomock_motor.AsyncMongoMockClient()["test"]
    envois = []

    async def modele(to, nom, langue, composants):
        envois.append((to, nom, composants))
        return {"ok": True, "message_id": "wamid.1"}

    async def texte(to, corps, **_):
        raise AssertionError("une invitation ne part jamais en texte libre")

    api = APIRouter(prefix="/api")
    attach_liluvine_send_webhook_routes(api=api, db=db, wa_send_text=texte, wa_send_template=modele)
    app = FastAPI()
    app.include_router(api)

    def envoyer(c, ident):
        corps = json.dumps({"id": ident, "to": "+22670000000", "message": "Invitation",
                            "invitation": {"nom": "BADINI Awa", "lien": "https://exemple.bf/suivre#a.b.c"}})
        ts = str(int(time.time()))
        return c.post("/api/webhook/liluvine-send", content=corps, headers={
            "Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
            "X-Signature": hmac.new(b"cle", f"{ts}.{corps}".encode(), hashlib.sha256).hexdigest()})

    with TestClient(app) as c:
        c.portal.call(db.liluvine_emetteurs.insert_one, {"code": "polleni", "nom": "Pollen-i", "secret": "cle", "actif": True})
        assert envoyer(c, "polleni-x-1").status_code == 503                    # modèle pas encore créé
        c.portal.call(db.settings.insert_one, {"_id": "global", "liluvine_modele_invitation": "invitation_suivi"})
        r = envoyer(c, "polleni-x-1")
        assert r.status_code == 200, r.text
    to, nom, composants = envois[0]
    assert (to, nom) == ("+22670000000", "invitation_suivi")
    assert [p["text"] for p in composants[0]["parameters"]] == ["*BADINI Awa*", "https://exemple.bf/suivre#a.b.c"]
    assert [b["parameters"][0]["payload"] for b in composants[1:]] == ["pfinv:oui:polleni:polleni-x-1",
                                                                      "pfinv:plus:polleni:polleni-x-1"]


def test_clic_accepter_seulement_du_bon_numero(monkeypatch):
    retours, reponses = [], []

    async def poster(db, emetteur, corps, delai=10):
        retours.append(corps)
        return True

    async def texte(to, corps):
        reponses.append(corps)

    monkeypatch.setattr(liluvine_relais, "_poster_retour", poster)

    async def scenario():
        db = mongomock_motor.AsyncMongoMockClient()["test"]
        await db.liluvine_emetteurs.insert_one({"code": "polleni", "secret": "cle", "actif": True})
        await db.liluvine_transmissions.insert_one({"emetteur": "polleni", "id_externe": "polleni-x-1", "ok": True,
                                                    "to": "+22670000000"})
        payload = "pfinv:oui:polleni:polleni-x-1"
        assert await invitation_suivi.traiter_bouton(db, "22611111111", payload, texte)   # autre numéro : ignoré
        assert await invitation_suivi.traiter_bouton(db, "22670000000", payload, texte)
        assert not await invitation_suivi.traiter_bouton(db, "22670000000", "accord_wa:oui", texte)
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert [r["choix"] for r in retours] == ["accepter"] and retours[0]["de"] == "+22670000000"
    assert len(reponses) == 1 and "accepté" in reponses[0]


# Lot 628 : message libre (fenêtre de 24 h ouverte) : mêmes identifiants de boutons que le modèle
def test_message_libre_memes_boutons_que_le_modele():
    from routes.invitation_suivi import composants_invitation, message_libre_invitation

    texte, boutons = message_libre_invitation("BADINI Awa", "https://exemple.test/suivre#x", "polleni", "id-1")
    assert "BADINI Awa" in texte and "https://exemple.test/suivre#x" in texte and "{{" not in texte
    assert [titre for _, titre in boutons] == ["Accepter", "Plus tard"]
    modele = composants_invitation("BADINI Awa", "https://exemple.test/suivre#x", "polleni", "id-1")
    assert [b for b, _ in boutons] == [c["parameters"][0]["payload"] for c in modele[1:]]
    assert len(texte) <= 1024      # limite WhatsApp d'un message à boutons


# Lot 628 : message libre (fenêtre de 24 h ouverte) : mêmes identifiants de boutons que le modèle
def test_message_libre_memes_boutons_que_le_modele():
    from routes.invitation_suivi import composants_invitation, message_libre_invitation

    texte, boutons = message_libre_invitation("BADINI Awa", "https://exemple.test/suivre#x", "polleni", "id-1")
    assert "BADINI Awa" in texte and "https://exemple.test/suivre#x" in texte and "{{" not in texte
    assert [titre for _, titre in boutons] == ["Accepter", "Plus tard"]
    modele = composants_invitation("BADINI Awa", "https://exemple.test/suivre#x", "polleni", "id-1")
    assert [b for b, _ in boutons] == [c["parameters"][0]["payload"] for c in modele[1:]]
    assert len(texte) <= 1024      # limite WhatsApp d'un message à boutons
