"""Lot 563 : pendant une Concentration active, un appel WhatsApp entrant est refusé (ne sonne pas, Liluvine ne décroche pas)."""
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

import consignes_liluvine as cl  # noqa: E402
import routes.appel_proprietaire as ap  # noqa: E402
import routes.appels_wa as aw  # noqa: E402


def lancer(c):
    return asyncio.new_event_loop().run_until_complete(c)


def webhook(call_id="wacid.C1"):
    return {"metadata": {"phone_number_id": "PN1"}, "contacts": [{"wa_id": "22670000001", "profile": {"name": "Awa"}}],
            "calls": [{"id": call_id, "event": "connect", "direction": "USER_INITIATED", "from": "22670000001", "timestamp": "1790000000",
                       "session": {"sdp": "v=0"}}]}


@pytest.fixture()
def env(monkeypatch):
    db = mongomock_motor.AsyncMongoMockClient()["sawali_lot563"]
    lancer(db.settings.insert_one({"_id": "global", "wa_phone_number_id": "PN1", "wa_access_token": "jeton"}))
    lancer(db.users.insert_one({"id": "sup", "role": "superviseur"}))
    envois = []

    async def faux(s, numero_id, chemin, corps):
        envois.append((numero_id, chemin, corps))
        return {"ok": True, "donnees": {}, "erreur": None}
    monkeypatch.setattr(ap, "_graph_post", faux)
    return db, envois


def activer_concentration(db, tenants):
    maintenant = datetime.utcnow()
    fiche = {"id": "k1", "nature": "reponse", "statut": "active", "instruction": "Je suis en réunion", "concentration": True,
             "debut": (maintenant - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), "fin": (maintenant + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
             "tenant": tenants[0] if tenants else "", "tenants": tenants}
    lancer(cl._enregistrer(db, [fiche]))


def test_sans_concentration_l_appel_sonne(env):
    db, envois = env
    lancer(aw.traiter_webhook_appels(db, webhook()))
    a = lancer(db.wa_appels.find_one({"id": "wacid.C1"}))
    assert a["statut"] == "sonne" and envois == []


def test_concentration_generale_refuse_l_appel(env):
    db, envois = env
    activer_concentration(db, [])
    lancer(aw.traiter_webhook_appels(db, webhook()))
    a = lancer(db.wa_appels.find_one({"id": "wacid.C1"}))
    assert a["statut"] == "refuse" and a["motif"] == "concentration" and a["refuse_par_nom"] == "Concentration"
    assert envois and envois[0][1] == "calls" and envois[0][2]["action"] == "reject" and envois[0][2]["call_id"] == "wacid.C1"


def test_concentration_d_un_autre_client_ne_touche_pas_cet_appel(env):
    db, envois = env
    activer_concentration(db, ["autre-client"])
    lancer(aw.traiter_webhook_appels(db, webhook()))
    assert lancer(db.wa_appels.find_one({"id": "wacid.C1"}))["statut"] == "sonne" and envois == []


def test_refus_impossible_chez_meta_l_appel_sonne_quand_meme(env, monkeypatch):
    db, envois = env
    activer_concentration(db, [])

    async def echec(s, numero_id, chemin, corps):
        return {"ok": False, "donnees": {}, "erreur": "refus"}
    monkeypatch.setattr(ap, "_graph_post", echec)
    lancer(aw.traiter_webhook_appels(db, webhook()))
    assert lancer(db.wa_appels.find_one({"id": "wacid.C1"}))["statut"] == "sonne"
    a = lancer(db.wa_appels.find_one({"id": "wacid.C1"}))
    assert a["sdp_offre"] == "v=0"                               # toujours décrochable : l'offre n'est pas effacée


# ---------------------------------------------------------------------------
# Lot 564 — Liluvine écrit à l'appelant refusé
# ---------------------------------------------------------------------------

def _activer(db, texte="Je suis en réunion, je vous rappelle plus tard."):
    prop = cl.proposition_concentration(texte, heures=2)
    lancer(_creer(db, prop, texte))


def _creer(db, prop, texte):
    async def f():
        toutes = await cl.charger(db)
        toutes.append({"id": "c1", "statut": "active", "concentration": True, "texte_reponse": texte, "tenants": [], **prop})
        await cl._enregistrer(db, toutes)
    return f()


def test_reponse_envoyee_a_l_appelant(env):
    db, _ = env
    lancer(db.wa_appels.insert_one({"id": "A1", "telephone": "22670000001"}))
    _activer(db)
    envoyes = []

    async def envoyeur(tel, texte):
        envoyes.append((tel, texte))
        return {"ok": True}
    assert lancer(aw.repondre_a_l_appelant(db, "A1", "22670000001", None, envoyeur)) == "envoyee"
    assert envoyes == [("22670000001", "Je suis en réunion, je vous rappelle plus tard.")]
    assert lancer(db.wa_appels.find_one({"id": "A1"}))["reponse_concentration"] == "envoyee"


def test_une_seule_reponse_par_heure_et_par_appelant(env):
    db, _ = env
    lancer(db.wa_appels.insert_many([{"id": "A1", "telephone": "22670000001"}, {"id": "A2", "telephone": "22670000001"}]))
    _activer(db)
    envoyes = []

    async def envoyeur(tel, texte):
        envoyes.append(tel)
        return {"ok": True}
    lancer(aw.repondre_a_l_appelant(db, "A1", "22670000001", None, envoyeur))
    assert lancer(aw.repondre_a_l_appelant(db, "A2", "22670000001", None, envoyeur)) == "ignoree"
    assert len(envoyes) == 1


def test_echec_d_envoi_note_sans_exception(env):
    db, _ = env
    lancer(db.wa_appels.insert_one({"id": "A1", "telephone": "22670000001"}))
    _activer(db)

    async def envoyeur(tel, texte):
        raise RuntimeError("fenêtre de 24 h fermée")
    assert lancer(aw.repondre_a_l_appelant(db, "A1", "22670000001", None, envoyeur)) == "echec"
    assert "fenêtre" in lancer(db.wa_appels.find_one({"id": "A1"}))["reponse_concentration_detail"]


def test_liste_noire_rien_envoye(env):
    db, _ = env
    lancer(db.wa_appels.insert_one({"id": "A1", "telephone": "22670000001"}))
    _activer(db)

    async def envoyeur(tel, texte):
        return {"ok": False, "bloque": True}
    assert lancer(aw.repondre_a_l_appelant(db, "A1", "22670000001", None, envoyeur)) == "ignoree"
