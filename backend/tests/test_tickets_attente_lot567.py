"""Lot 567 — numéro de ticket d'attente donné par Liluvine sur WhatsApp quand une consigne active contient « @ticket »."""
import asyncio
from datetime import datetime

import mongomock_motor

import consignes_liluvine as cl
import tickets_attente as ta

BLOC = "\n\n[CONSIGNES DU MOMENT]\n- Réponds : « Nous sommes fermés. Votre numéro de ticket est @ticket. »"
JOUR = datetime(2026, 12, 14, 10, 0)


def _base():
    return mongomock_motor.AsyncMongoMockClient()["t"]


def _pas(*valeurs):
    """Pas « aléatoires » imposés par le test, dans l'ordre."""
    it = iter(valeurs)
    return lambda: next(it)


def test_forme_du_numero_et_code_du_client():
    assert ta.former_numero("SAWALI", 2026, 3) == "#LLV-SAWALI-202603"
    assert ta.former_numero("SAWALI", 2026, 104) == "#LLV-SAWALI-2026104"      # au-delà de 99 : le compteur s'allonge
    assert ta.code_client(None) == "SAWALI" and ta.code_client({"role": "admin", "client_code": "X"}) == "SAWALI"
    assert ta.code_client({"role": "client", "client_code": "cab-01"}) == "CAB01"
    assert ta.code_client({"role": "client", "company": "Pharmacie de l'Étoile du Nord"}) == "PHARMACIEDEL"
    assert ta.code_client({"role": "client", "company": "…"}) == "SAWALI"       # rien d'exploitable : code de la plateforme


def test_pas_aleatoire_entre_1_et_9():
    tires = {ta.pas_aleatoire() for _ in range(400)}
    assert tires <= set(range(1, 10)) and len(tires) > 3


def test_compteur_avance_par_pas_et_repart_chaque_annee():
    async def scenario():
        db = _base()
        pas = _pas(3, 4, 9)
        assert await ta.prochain_numero(db, "SAWALI", JOUR, pas) == "#LLV-SAWALI-202603"
        assert await ta.prochain_numero(db, "SAWALI", JOUR, pas) == "#LLV-SAWALI-202607"       # l'exemple du propriétaire : 03 puis 07
        assert await ta.prochain_numero(db, "CAB", JOUR, pas) == "#LLV-CAB-202609"            # un compteur par client
        assert await ta.prochain_numero(db, "SAWALI", datetime(2027, 1, 2), lambda: 2) == "#LLV-SAWALI-202702"
    asyncio.run(scenario())


def test_un_contact_garde_son_ticket_dans_la_journee():
    async def scenario():
        db = _base()
        a = await ta.ticket_du_contact(db, "22670000001", "", JOUR, lambda: 5)
        assert a == "#LLV-SAWALI-202605"
        assert await ta.ticket_du_contact(db, "22670000001", "", JOUR.replace(hour=17), lambda: 5) == a      # même jour : même ticket
        b = await ta.ticket_du_contact(db, "22670000002", "", JOUR, lambda: 2)
        assert b == "#LLV-SAWALI-202607"                                                                     # contact suivant : numéro suivant
        assert await ta.ticket_du_contact(db, "22670000001", "", datetime(2026, 12, 15, 8, 0), lambda: 1) == "#LLV-SAWALI-202608"   # lendemain : nouveau
        # le ticket est noté sans effacer le reste de la fiche du contact
        await db.liluvine_wa_autoreply_state.update_one({"phone_digits": "22670000003"}, {"$set": {"last_replied_at": "x"}}, upsert=True)
        await ta.ticket_du_contact(db, "22670000003", "", JOUR, lambda: 1)
        fiche = await db.liluvine_wa_autoreply_state.find_one({"phone_digits": "22670000003"})
        assert fiche["last_replied_at"] == "x" and fiche["ticket_attente"]["jour"] == "2026-12-14"
    asyncio.run(scenario())


def test_code_du_client_de_la_ligne():
    async def scenario():
        db = _base()
        await db.users.insert_one({"id": "c1", "role": "client", "client_code": "ALB"})
        assert (await ta.ticket_du_contact(db, "22670000001", "c1", JOUR, lambda: 4)) == "#LLV-ALB-202604"
    asyncio.run(scenario())


def test_remplacement_dans_la_reponse():
    async def scenario():
        db = _base()
        # 1) consigne avec @ticket et réponse avec @ticket : remplacé, même numéro dans tous les messages
        r = await ta.remplacer_dans_reponse(db, ["Fermé. Ticket : @ticket.", "Gardez bien le @TICKET"], BLOC, "22670000001", "")
        numero = r[0].split("Ticket : ")[1].rstrip(".")
        assert __import__("re").fullmatch(r"#LLV-SAWALI-\d{4}0[1-9]", numero) and "@ticket" not in " ".join(r).lower()
        assert r[1] == f"Gardez bien le {numero}"
        # 2) l'IA n'a pas écrit @ticket : rien ne change, aucun numéro consommé
        avant = await db.counters.find_one({})
        assert await ta.remplacer_dans_reponse(db, ["Bonjour"], BLOC, "22670000009", "") == ["Bonjour"]
        assert await db.counters.find_one({}) == avant and await db.liluvine_wa_autoreply_state.find_one({"phone_digits": "22670000009"}) is None
        # 3) @ticket dans la réponse mais AUCUNE consigne ne le demande : retiré, jamais envoyé tel quel, aucun numéro donné
        assert await ta.remplacer_dans_reponse(db, ["Votre ticket : @ticket merci"], "[CONSIGNES]\n- Réponds X", "22670000009", "") == ["Votre ticket : merci"]
        assert await db.counters.find_one({}) == avant
    asyncio.run(scenario())


def test_panne_de_la_base_la_reponse_part_sans_marqueur():
    class BaseEnPanne:
        def __getattr__(self, nom):
            raise RuntimeError("base injoignable")
    r = asyncio.run(ta.remplacer_dans_reponse(BaseEnPanne(), ["Ticket @ticket"], BLOC, "22670000001", ""))
    assert r == ["Ticket"]


def test_bloc_des_consignes_previent_l_ia():
    now = cl.maintenant()
    consignes = [{"id": "a", "nature": "reponse", "statut": "active", "instruction": "Dis que nous sommes fermés et donne le ticket @ticket", "debut": "", "fin": ""}]
    bloc = cl.bloc_prompt(consignes, "", now)
    assert "n'invente jamais de numéro de ticket" in bloc and ta.demande_ticket(bloc)
    sans = cl.bloc_prompt([{**consignes[0], "instruction": "Dis que nous sommes fermés"}], "", now)
    assert "ticket" not in sans.lower() and not ta.demande_ticket(sans)       # sans @ticket : le prompt reste comme avant
    assert "@ticket" in ta.INSTRUCTION_WHATSAPP
