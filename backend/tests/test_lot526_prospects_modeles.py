"""Lot 526 — tous les contacts détectés par les modèles de réponse aux publicités sont marqués « Prospect » (rattrapage)."""
import asyncio

import pytest

mongomock_motor = pytest.importorskip("mongomock_motor")

from routes.marquage_prospect_pub import fiche_par_numero, rattraper_prospects_modeles  # noqa: E402


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _base(actif=True):
    db = mongomock_motor.AsyncMongoMockClient()["test_lot526"]
    reglage = {} if actif else {"liluvine_wa_prospect_pub_marquage": False}
    _run(db.settings.insert_one({"_id": "global", **reglage}))
    _run(db.directory_contacts.insert_many([
        {"id": "c1", "name": "A", "phone_digits": "22670000001", "tags": []},                     # par identifiant
        {"id": "c2", "name": "B", "whatsapp": "+22670000002", "tags": ["client"]},                # par numéro seulement
        {"id": "c3", "name": "C", "phone_digits": "22670000003", "tags": ["prospect"]},           # déjà prospect
        {"id": "c4", "name": "Équipe", "phone_digits": "22670000004", "wa_user_link": "u1", "tags": []},   # utilisateur du système
    ]))
    _run(db.wa_pending_imports.insert_one({"phone_digits": "22670000005"}))                       # inconnu, encadré « à importer »
    _run(db.liluvine_contact_interactions.insert_many([
        {"kind": "ad_template", "contact_id": "c1", "phone_digits": "22670000001", "created_at": "2026-12-01"},
        {"kind": "ad_template", "contact_id": "c1", "phone_digits": "22670000001", "created_at": "2026-12-02"},   # doublon
        {"kind": "ad_template", "contact_id": None, "phone_digits": "22670000002", "created_at": "2026-12-03"},
        {"kind": "ad_template", "contact_id": "c3", "phone_digits": "22670000003", "created_at": "2026-12-04"},
        {"kind": "ad_template", "contact_id": "c4", "phone_digits": "22670000004", "created_at": "2026-12-05"},
        {"kind": "ad_template", "contact_id": None, "phone_digits": "22670000005", "created_at": "2026-12-06"},
        {"kind": "fuzzy_command", "contact_id": None, "phone_digits": "22670000009", "created_at": "2026-12-07"},  # autre type : ignoré
    ]))
    return db


def _tags(db, cid):
    return _run(db.directory_contacts.find_one({"id": cid}))["tags"]


def test_rattrapage_ne_marque_que_les_numeros_absents_de_la_base():
    # Lot 600 : les fiches existantes ne sont jamais modifiées, même détectées par un modèle
    db = _base()
    bilan = _run(rattraper_prospects_modeles(db))
    assert bilan == {"actif": True, "numeros": 5, "deja_en_base": 4, "a_importer": 1}
    assert _tags(db, "c1") == [] and _tags(db, "c2") == ["client"] and _tags(db, "c4") == []
    assert _tags(db, "c3") == ["prospect"]                 # étiquette posée avant : conservée
    assert _run(db.wa_pending_imports.find_one({"phone_digits": "22670000005"}))["prospect_pub"] is True


def test_etiquette_retiree_a_la_main_ne_revient_pas():
    db = _base()
    _run(db.directory_contacts.update_one({"id": "c3"}, {"$set": {"tags": []}}))
    _run(rattraper_prospects_modeles(db))
    assert _tags(db, "c3") == []


def test_reglage_desactive_ne_touche_a_rien():
    db = _base(actif=False)
    bilan = _run(rattraper_prospects_modeles(db))
    assert bilan["actif"] is False and bilan["numeros"] == 0
    assert _tags(db, "c1") == []


def test_fiche_par_numero():
    db = _base()
    assert _run(fiche_par_numero(db, "22670000002"))["id"] == "c2"
    assert _run(fiche_par_numero(db, "")) is None
