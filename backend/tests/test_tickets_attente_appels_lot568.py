"""Lot 568 — numéro de ticket d'attente donné par Liluvine PENDANT UN APPEL quand une consigne active contient « @ticket »."""
import asyncio
import os
import re
import sys

from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("REACT_APP_BACKEND_URL", "http://localhost:9")

import tickets_attente as ta  # noqa: E402

TEL = "22670000001"


def _db():
    return AsyncMongoMockClient()["essai"]


def _go(coro):
    return asyncio.run(coro)


def test_forme_orale_nombre_seul():
    # Lot 569 : la voix ne dit que le nombre qui suit l'année
    assert ta.pour_la_voix("Votre ticket est #LLV-SAWALI-202603.") == "Votre ticket est 3."
    assert ta.pour_la_voix("ticket LLV-ALBARKA-2026104, merci") == "ticket 104, merci"   # « # » déjà retiré, compteur à 3 chiffres
    assert ta.pour_la_voix("Bonjour, rappelez-nous demain.") == "Bonjour, rappelez-nous demain."


def test_ticket_donne_pendant_l_appel_et_note_sur_l_appel():
    async def essai():
        db = _db()
        await db.wa_appels.insert_one({"id": "a1", "telephone": TEL, "client_id": ""})
        prompt = "Tu es Liluvine." + ta.INSTRUCTION_APPEL
        rep = await ta.remplacer_dans_appel(db, "Votre numéro de ticket est @ticket, gardez-le.", prompt, "a1")
        numero = (await db.wa_appels.find_one({"id": "a1"}))["ticket_attente"]
        return rep, numero
    rep, numero = _go(essai())
    assert re.fullmatch(r"#LLV-SAWALI-\d{4}\d{2,}", numero)
    assert rep == f"Votre numéro de ticket est {numero}, gardez-le."


def test_meme_ticket_par_message_puis_par_appel_le_meme_jour():
    async def essai():
        db = _db()
        par_message = await ta.ticket_du_contact(db, TEL, "")
        await db.wa_appels.insert_one({"id": "a2", "telephone": "+" + TEL, "client_id": ""})
        rep = await ta.remplacer_dans_appel(db, "Ticket @ticket.", "x" + ta.INSTRUCTION_APPEL, "a2")
        return par_message, rep
    par_message, rep = _go(essai())
    assert rep == f"Ticket {par_message}."


def test_sans_consigne_ticket_le_marqueur_est_retire_et_rien_n_est_delivre():
    async def essai():
        db = _db()
        await db.wa_appels.insert_one({"id": "a3", "telephone": TEL})
        rep = await ta.remplacer_dans_appel(db, "Votre ticket est @ticket.", "Tu es Liluvine.", "a3")
        return rep, await db.wa_appels.find_one({"id": "a3"}), await db.counters.count_documents({})
    rep, appel, compteurs = _go(essai())
    assert "@ticket" not in rep and "LLV" not in rep
    assert "ticket_attente" not in appel and compteurs == 0


def test_reponse_sans_marqueur_inchangee_et_panne_de_base_sans_exception():
    class Casse:
        def __getattr__(self, nom):
            raise RuntimeError("base indisponible")
    assert _go(ta.remplacer_dans_appel(Casse(), "Bonjour.", "x" + ta.INSTRUCTION_APPEL, "a")) == "Bonjour."
    rep = _go(ta.remplacer_dans_appel(Casse(), "Ticket @ticket.", "x" + ta.INSTRUCTION_APPEL, "a"))
    assert "@ticket" not in rep


def test_le_ticket_est_ecrit_a_l_appelant_apres_l_appel():
    async def essai():
        db = _db()
        envois = []

        async def envoyeur(tel, texte):
            envois.append((tel, texte))
            return {"ok": True}
        await db.wa_appels.insert_one({"id": "a4", "telephone": TEL, "ticket_attente": "#LLV-SAWALI-202603"})
        await db.wa_appels.insert_one({"id": "a5", "telephone": TEL})                      # appel sans ticket : rien n'est envoyé
        etats = [await ta.ecrire_a_l_appelant(db, "a4", envoyeur), await ta.ecrire_a_l_appelant(db, "a5", envoyeur)]

        async def refus(tel, texte):
            raise RuntimeError("fenêtre de 24 h fermée")
        etats.append(await ta.ecrire_a_l_appelant(db, "a4", refus))
        return etats, envois, (await db.wa_appels.find_one({"id": "a4"}))["ticket_attente_envoi"]
    etats, envois, note = _go(essai())
    assert etats == ["envoye", "", "envoye"] and note == "envoye"      # lot 569 : un seul message écrit par appel
    assert len(envois) == 1 and envois[0][0] == TEL and "#LLV-SAWALI-202603" in envois[0][1]


def test_le_style_telephone_garde_le_marqueur_puis_la_voix_l_epelle():
    # La chaîne de nettoyage d'une réponse parlée ne doit ni retirer « @ticket » ni casser le numéro
    import routes.liluvine_decroche as ld
    texte, _ = ld.analyser_reponse("Nous sommes occupés. Votre numéro de ticket d'attente est @ticket, gardez-le. [FIN]")
    texte = ld.limiter_mots(ld.style_telephone(texte, deja_salue=True), 30)
    assert "@ticket" in texte
    dit = ld.nettoyer_pour_voix(ta.appliquer([texte], "#LLV-SAWALI-202603")[0])
    assert "LLV-SAWALI-202603" in dit
    phrases = ld.decouper_phrases(ta.pour_la_voix(dit))
    assert any("ticket d'attente est 3," in p for p in phrases) and not any("LLV" in p for p in phrases)


def test_prompt_de_l_appel_porte_l_instruction_seulement_si_demandee():
    import routes.liluvine_decroche as ld
    assert ld.suite_ticket_apres("Base", ta.INSTRUCTION_APPEL).endswith(ta.INSTRUCTION_APPEL)
    assert ld.suite_ticket_apres("Base", "") == "Base"
    assert "@ticket" in ta.INSTRUCTION_APPEL


def test_lot569_le_texte_complet_avec_le_numero_entier_est_ecrit_a_l_appelant():
    async def essai():
        db = _db()
        envois = []

        async def envoyeur(tel, texte):
            envois.append(texte)
            return {"ok": True}
        await db.wa_appels.insert_one({"id": "a6", "telephone": TEL, "client_id": ""})
        dit = await ta.remplacer_dans_appel(db, "Nous sommes occupés. Votre numéro de ticket est @ticket, gardez-le.", "x" + ta.INSTRUCTION_APPEL, "a6")
        await ta.ecrire_a_l_appelant(db, "a6", envoyeur)
        return dit, envois
    dit, envois = _go(essai())
    assert envois == ["🎫 " + dit] and re.search(r"#LLV-SAWALI-\d{6,}", envois[0])


def test_lot569_envoi_refuse_note_en_echec():
    async def essai():
        db = _db()

        async def refus(tel, texte):
            raise RuntimeError("fenêtre de 24 h fermée")
        await db.wa_appels.insert_one({"id": "a7", "telephone": TEL, "ticket_attente": "#LLV-SAWALI-202603"})
        return await ta.ecrire_a_l_appelant(db, "a7", refus), (await db.wa_appels.find_one({"id": "a7"}))["ticket_attente_envoi"]
    assert _go(essai()) == ("echec", "echec")
