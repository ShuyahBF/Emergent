"""Lot 539 — consultation des consignes en premier : résumé sans texte, raisons des consignes non actives."""
import asyncio
from datetime import datetime, timedelta

import mongomock_motor

import consignes_liluvine as cl


def _fmt(d):
    return d.strftime("%Y-%m-%dT%H:%M")


def test_consulter_en_premier_compte_actives_et_explique_les_autres():
    async def scenario():
        db = mongomock_motor.AsyncMongoMockClient()["t"]
        now = cl.maintenant()
        consignes = [
            {"id": "a1", "nature": "reponse", "statut": "active", "instruction": "Réponds X", "debut": _fmt(now - timedelta(hours=1)), "fin": _fmt(now + timedelta(hours=1))},
            {"id": "a2", "nature": "reponse", "statut": "suspendue", "instruction": "Y", "debut": "", "fin": ""},
            {"id": "a3", "nature": "reponse", "statut": "active", "instruction": "Z", "debut": _fmt(now + timedelta(days=1)), "fin": ""},
            {"id": "a4", "nature": "reponse", "statut": "active", "instruction": "W", "tenants": ["autre"], "debut": "", "fin": ""},
        ]
        await db.settings.update_one({"_id": cl.ID_CONSIGNES}, {"$set": {"consignes": consignes}}, upsert=True)
        r = await cl.consulter_en_premier(db, "client1")
        assert r["actives"] == 1 and r["total"] == 4
        raisons = {x["id"]: x["raison"] for x in r["autres"]}
        assert raisons == {"a2": "statut=suspendue", "a3": "hors_periode", "a4": "autre_client"}
        assert "Réponds X" not in str(r)          # jamais le texte d'une consigne dans le résumé
    asyncio.run(scenario())


def test_placer_en_dernier_ne_double_jamais_le_rappel():
    """Lot 540 : rappelée après le bloc de classement, la consigne reste en toute fin, avec UN SEUL rappel."""
    bloc = "\n\n[CONSIGNES DU MOMENT — x]\n- Réponds X"
    texte = "base" + bloc + "\nautre"
    une = cl.placer_en_dernier(texte, bloc)
    deux = cl.placer_en_dernier(une + "\n[CLASSEMENT ...]", bloc)
    assert deux.endswith(cl.RAPPEL_FINAL) and deux.count(cl.RAPPEL_FINAL) == 1 and deux.count("Réponds X") == 1
    assert deux.index("[CLASSEMENT") < deux.index("Réponds X")


def test_decouper_messages_lot541():
    """Lot 541 : « …puis ajoute… » = 2 messages séparés par ===MESSAGE=== ; marqueur toujours retiré ; 3 messages au plus."""
    assert cl.decouper_messages("Bonjour A\n===MESSAGE===\nSi vous voulez B") == ["Bonjour A", "Si vous voulez B"]
    assert cl.decouper_messages("Un seul message") == ["Un seul message"]
    assert cl.decouper_messages("A\n  ===  MESSAGE  ===  \nB\n===MESSAGE===\nC\n===MESSAGE===\nD") == ["A", "B", "C\n\nD"]
    assert all("MESSAGE===" not in m for m in cl.decouper_messages("===MESSAGE===\nA\n===MESSAGE===\n"))
    assert "===MESSAGE===" in cl.RAPPEL_FINAL            # l'IA est bien informée du séparateur


def test_bloc_donne_la_formulation_d_origine_lot542():
    """Lot 542 : le « puis… » de la phrase d'origine arrive à l'IA, même si la reformulation l'a fondu."""
    c = {"id": "x", "nature": "reponse", "statut": "active", "instruction": "Réponds A. Si vous voulez, B.",
         "texte": 'Tu réponds : "A". Puis après cela ajoute "B"', "debut": "", "fin": ""}
    bloc = cl.bloc_prompt([c], "")
    assert "Puis après cela ajoute" in bloc and "Réponds A." in bloc
    c2 = dict(c, texte="Réponds A. Si vous voulez, B.")        # identique : pas de doublon
    assert "Formulation d'origine" not in cl.bloc_prompt([c2], "")


def test_decoupe_par_le_code_lot543():
    """Lot 543 : la consigne réelle du 12/12/2026, réponse de l'IA en un seul bloc → 2 messages."""
    origine = ('A partir de ce samedi tu ne réponds simplement que: "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi. '
               'Passez un bon week end". Pas d\'autres messages. Puis après cela ajoute "Si vous souhaitez néanmoins laisser un message je peux l\'enregistrer"')
    rep = "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi 14 décembre 2026 à 8h00. Passez un bon week end. Si vous souhaitez néanmoins laisser un message je peux l'enregistrer pour le remettre lundi."
    msgs = cl.decouper_selon_formulation(rep, [origine])
    assert len(msgs) == 2 and msgs[0].endswith("bon week end.") and msgs[1].startswith("Si vous souhaitez")
    assert cl.decouper_selon_formulation(rep, ['Réponds "Désolé nous ne sommes pas disponibles" seulement et "Si vous souhaitez" rien d autre']) == [rep]   # pas d'indice de suite
    assert cl.decouper_selon_formulation("Réponse sans la 2e phrase.", [origine]) == ["Réponse sans la 2e phrase."]                                    # citation absente : un seul message
    assert cl.decouper_selon_formulation(rep, []) == [rep]


def test_consigne_deja_envoyee_lot544():
    """Lot 544 : le texte de la consigne a déjà été envoyé dans cette conversation → l'état « message laissé » est détecté."""
    import mongomock_motor
    origine = 'Tu réponds : "Désolé nous ne sommes pas disponibles durant tout ce week end". Puis ajoute "Si vous souhaitez laisser un message je peux l\'enregistrer"'

    async def scenario():
        db = mongomock_motor.AsyncMongoMockClient()["t2"]
        assert await cl.consigne_deja_envoyee(db, "s1", [origine]) is False                       # rien envoyé encore
        await db.liluvine_pro_messages.insert_one({"session_id": "s1", "role": "assistant", "created_at": (__import__("datetime").datetime.now(__import__("datetime").timezone.utc) - __import__("datetime").timedelta(minutes=20)).isoformat(),
                                                   "content": "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi."})   # lot 549 : date relative (fenêtre de 2 h)
        assert await cl.consigne_deja_envoyee(db, "s1", [origine]) is True
        assert await cl.consigne_deja_envoyee(db, "autre", [origine]) is False                    # autre conversation
        assert await cl.consigne_deja_envoyee(db, "s1", []) is False
    asyncio.run(scenario())


def test_retirer_texte_consigne_lot545():
    """Lot 545 : le cas réel du 12/12/2026 (texte répété, puis remerciement) ne laisse que le remerciement."""
    origine = ('Tu réponds : "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi". '
               'Puis ajoute "Si vous souhaitez néanmoins laisser un message je peux l\'enregistrer"')
    repete = "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi 14 décembre 2026 à 8h00. Si vous souhaitez néanmoins laisser un message je peux l'enregistrer pour le remettre lundi."
    merci = "Merci de laisser votre message. Je confirme qu'il sera transmis dès lundi."
    assert cl.retirer_texte_consigne([repete, merci], [origine]) == [merci]                 # deux messages : le répété est supprimé
    assert cl.retirer_texte_consigne([repete + " " + merci], [origine]) == [merci]          # un seul bloc : on garde la suite
    assert cl.retirer_texte_consigne([merci], [origine]) == [merci]                          # rien à retirer
    assert cl.retirer_texte_consigne([repete], [origine]) == [repete]                        # jamais de réponse vide
    assert cl.retirer_texte_consigne([repete, merci], []) == [repete, merci]
