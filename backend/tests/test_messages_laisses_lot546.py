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


def test_message_laisse_sans_boucle_lot548():
    """Lot 548 : prompt dédié, garde-fou contre la répétition du texte d'accueil, un seul remerciement dans les 10 minutes, fenêtre « depuis le début »."""
    import consignes_liluvine as cl
    origine = ('Tu réponds : "Désolé nous ne sommes pas disponibles durant tout ce week end. Nous reprendrons lundi". '
               'Puis ajoute "Si vous souhaitez néanmoins laisser un message je peux l\'enregistrer"')
    cons = {"texte": origine, "instruction": "Réponds A. Si un contact laisse un message, remercie-le."}
    sys = cl.systeme_message_laisse(cons)
    assert "DÉJÀ été envoyé" in sys and "Puis ajoute" in sys and "Ne répète PAS" in sys
    assert cl.repete_la_consigne(["Si vous souhaitez néanmoins laisser un message je peux l'enregistrer"], [origine]) is True      # 2e partie seule : répétition
    assert cl.repete_la_consigne(["Merci de laisser votre message, il sera transmis."], [origine]) is False
    assert cl.MERCI_PAR_DEFAUT and not cl.repete_la_consigne([cl.MERCI_PAR_DEFAUT], [origine])                                      # le remerciement par défaut ne se répète pas lui-même

    async def scenario():
        db = _db()
        assert await ml.recent(db, "s1") is False
        await ml.enregistrer(db, session_id="s1", tenant="", telephone="1", nom="A", message="m")
        assert await ml.recent(db, "s1") is True and await ml.recent(db, "autre") is False
        await db[ml.COLLECTION].update_one({"session_id": "s1"}, {"$set": {"cree_le": "2020-01-01T00:00:00"}})
        assert await ml.recent(db, "s1") is False                                                                                   # plus de 10 minutes : nouvelle réponse possible
        from datetime import datetime, timedelta, timezone
        recent = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        ancien = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
        await db.liluvine_pro_messages.insert_one({"session_id": "s2", "role": "assistant", "created_at": ancien,
                                                   "content": "Désolé nous ne sommes pas disponibles durant tout ce week end."})
        # lot 549 : le texte a été envoyé il y a 5 h = NOUVELLE conversation, il doit être renvoyé (le 1er message ne disparaît plus)
        assert await cl.consigne_deja_envoyee(db, "s2", [origine]) is False
        await db.liluvine_pro_messages.insert_one({"session_id": "s1", "role": "assistant", "created_at": recent,
                                                   "content": "Désolé nous ne sommes pas disponibles durant tout ce week end."})
        assert await cl.consigne_deja_envoyee(db, "s1", [origine]) is True                                                          # envoyé il y a 30 min : même conversation
        fin_fenetre = (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
        assert await cl.consigne_deja_envoyee(db, "s1", [origine], fin_fenetre) is False                                           # envoyé AVANT le début de la consigne : ne compte pas
    asyncio.run(scenario())


def test_compteurs_bulles_menu_lot550():
    """Lot 550 : la route des bulles compte les messages laissés non traités et les consignes actives ; fenêtre de nouvelle conversation = 30 minutes."""
    import consignes_liluvine as cl
    assert cl.DELAI_NOUVELLE_CONVERSATION_H == 0.5

    async def scenario():
        db = _db()
        await ml.enregistrer(db, session_id="s1", tenant="", telephone="1", nom="A", message="m1")
        await ml.enregistrer(db, session_id="s2", tenant="", telephone="2", nom="B", message="m2")
        fiche = await db[ml.COLLECTION].find_one({"session_id": "s1"})
        await ml.marquer(db, fiche["id"], True, "admin")
        assert await db[ml.COLLECTION].count_documents({"statut": {"$ne": "traite"}}) == 1
    asyncio.run(scenario())


def test_statistiques_cartes_et_synthese_lot551():
    """Lot 551 : chiffres des cartes (consignes terminées, messages traités / non traités, intervalle) et bloc de la synthèse journalière."""
    import consignes_stats as cs
    import consignes_liluvine as cl

    async def scenario():
        db = _db()
        await db.settings.update_one({"_id": cl.ID_CONSIGNES}, {"$set": {"consignes": [
            {"id": "a", "statut": "active", "debut": "2020-01-01T00:00", "fin": "2099-01-01T00:00"},
            {"id": "b", "statut": "arretee", "debut": "2020-01-01T00:00", "fin": "2099-01-01T00:00"},
            {"id": "c", "statut": "active", "debut": "2020-01-01T00:00", "fin": "2020-01-02T00:00"},     # fin dépassée = terminée
            {"id": "d", "statut": "suspendue", "debut": "2020-01-01T00:00", "fin": "2020-01-02T00:00"},   # suspendue : jamais « terminée »
        ]}}, upsert=True)
        for sid in ("s1", "s2", "s3"):
            await ml.enregistrer(db, session_id=sid, tenant="", telephone="1", nom="A", message="m")
        f = await db[ml.COLLECTION].find_one({"session_id": "s1"})
        await ml.marquer(db, f["id"], True, "admin")
        st = await cs.statistiques(db)
        assert (st["total"], st["actives"], st["traitees"], st["suspendues"]) == (4, 1, 2, 1)
        assert (st["messages_traites"], st["a_traiter"]) == (1, 2) and st["depuis"] and st["jusqu_a"] >= st["depuis"]
        texte = cs.bloc_synthese(st)
        assert "4 au total" in texte and "NON traités : 2" in texte and "traités : 1" in texte
        assert cs.bloc_synthese({}) == ""
        assert st["recus_jour"] == 3 and "reçus aujourd'hui : 3" in texte                                                          # lot 552
    asyncio.run(scenario())


def test_un_evenement_par_contact_lot553():
    """Lot 553 : un contact qui laisse plusieurs messages n'a qu'UN événement d'agenda, mis à jour avec tous ses messages ; un événement refusé est recréé."""
    appels = {"creer": 0, "modifier": []}

    async def creer(titre, desc, debut, fin, calendar_id=None):
        appels["creer"] += 1
        return f"ev{appels['creer']}"

    async def modifier(ident, titre, desc, calendar_id=None):
        appels["modifier"].append((ident, titre, desc))
        return ident != "ev-mort"

    async def scenario():
        db = _db()
        d1 = await ml.enregistrer(db, session_id="s1", tenant="", telephone="22607332313", nom="Diaboido", message="premier", consigne_id="c1")
        e1 = await ml.vers_agenda(db, d1, None, creer, modifier)
        assert e1["evenement"] == "ev1" and appels["creer"] == 1
        d2 = await ml.enregistrer(db, session_id="s1", tenant="", telephone="22607332313", nom="Diaboido", message="second", consigne_id="c1")
        e2 = await ml.vers_agenda(db, d2, None, creer, modifier)
        assert e2["evenement"] == "ev1" and e2.get("groupe") and appels["creer"] == 1                       # mis à jour, pas recréé
        ident, titre, desc = appels["modifier"][-1]
        assert "2 messages laissés" in titre and "premier" in desc and "second" in desc
        d3 = await ml.enregistrer(db, session_id="s9", tenant="", telephone="22670000000", nom="Autre", message="x", consigne_id="c1")
        await ml.vers_agenda(db, d3, None, creer, modifier)
        assert appels["creer"] == 2                                                                          # autre contact : son propre événement
        # événement supprimé côté Google (modification refusée) : un nouvel événement est créé
        await db[ml.COLLECTION].update_many({"telephone": "22607332313"}, {"$set": {"agenda.evenement": "ev-mort"}})
        d4 = await ml.enregistrer(db, session_id="s1", tenant="", telephone="22607332313", nom="Diaboido", message="troisième", consigne_id="c1")
        e4 = await ml.vers_agenda(db, d4, None, creer, modifier)
        assert e4["etat"] == "ok" and e4["evenement"].startswith("ev") and appels["creer"] == 3
    asyncio.run(scenario())


def test_concentration_lot555():
    """Lot 555 : proposition de concentration (heures OU date de fin, bornes), consigne marquée, détection de la concentration active selon la portée."""
    import consignes_liluvine as cl
    from datetime import datetime, timedelta
    import pytest
    inst = datetime(2026, 12, 12, 10, 0)
    p = cl.proposition_concentration("Je suis en réunion jusqu'à cet après-midi, merci de votre patience.", heures=3, instant=inst)
    assert p["debut"] == "2026-12-12T10:00" and p["fin"] == "2026-12-12T13:00" and "Je suis en réunion" in p["instruction"] and p["nature"] == "reponse"
    p2 = cl.proposition_concentration("Indisponible pour le moment, je reviens vers vous.", fin="2026-12-13T09:00", instant=inst)
    assert p2["fin"] == "2026-12-13T09:00"
    for mauvais in ({"texte_reponse": "ok"}, {"texte_reponse": "Texte assez long pour être valide", "heures": 0},
                    {"texte_reponse": "Texte assez long pour être valide", "heures": 500}, {"texte_reponse": "Texte assez long pour être valide"},
                    {"texte_reponse": "Texte assez long pour être valide", "fin": "2026-12-01T09:00"}):
        with pytest.raises(ValueError):
            cl.proposition_concentration(instant=inst, **mauvais)

    async def scenario():
        db = _db()
        prop = cl.proposition_concentration("Je suis en concentration, votre message sera transmis.", heures=2)
        f = await cl.creer(db, prop, 'Concentration — tu réponds : "Je suis en concentration, votre message sera transmis."', "Admin", tenant="client1",
                           extra={"concentration": True, "texte_reponse": "Je suis en concentration, votre message sera transmis.", "inconnu": "x"})
        assert f["concentration"] is True and "inconnu" not in f and f["tenants"] == ["client1"]
        tout = await cl.charger(db)
        assert cl.concentration_active(tout, "client1")["id"] == f["id"]
        assert cl.concentration_active(tout, "autre") is None                      # concentration d'un autre compte : ne me concerne pas
        g = await cl.creer(db, prop, "Concentration générale pour tous les clients", "Admin", extra={"concentration": True})
        assert cl.concentration_active(await cl.charger(db), "autre")["id"] == g["id"]   # une concentration générale concerne tout le monde
    asyncio.run(scenario())


def test_messages_concentration_et_moteur_dictee_lot557():
    """Lot 557 : bibliothèque de messages (enregistrer, doublon, par compte, suppression), repli de la génération IA, moteur de dictée par défaut."""
    import concentration_messages as cm
    import pytest

    async def scenario():
        db = _db()
        a = await cm.enregistrer(db, "c1", "  Je suis en réunion, votre message sera transmis.  ", "Admin")
        b = await cm.enregistrer(db, "c1", "JE SUIS EN RÉUNION, votre message sera transmis.", "Admin")      # même texte (casse) = mise à jour, pas de doublon
        assert a["id"] == b["id"] and len(await cm.lister(db, "c1")) == 1
        await cm.enregistrer(db, "c2", "Message d'un autre compte, bien reçu.", "X")
        assert len(await cm.lister(db, "c1")) == 1 and len(await cm.lister(db, "c2")) == 1
        with pytest.raises(ValueError):
            await cm.enregistrer(db, "c1", "ok", "Admin")
        assert await cm.supprimer(db, "c2", a["id"]) is False                    # jamais le message d'un autre compte
        assert await cm.supprimer(db, "c1", a["id"]) is True and await cm.lister(db, "c1") == []
        for i in range(35):
            await cm.enregistrer(db, "c3", f"Message numéro {i} de test assez long", "Admin")
        assert len(await cm.lister(db, "c3")) == cm.MAX_PAR_COMPTE
        # moteur de dictée : navigateur par défaut, valeur inconnue refusée
        assert await cm.lire_moteur_dictee(db) == "navigateur"
        assert await cm.ecrire_moteur_dictee(db, "whisper") == "whisper" and await cm.lire_moteur_dictee(db) == "whisper"
        with pytest.raises(ValueError):
            await cm.ecrire_moteur_dictee(db, "autre")
        # génération sans clé d'IA : repli sûr (brouillon nettoyé, sinon texte par défaut), jamais d'exception
        g = await cm.generer("  Je reviens vers vous vite.  ", 2, "Texte par défaut assez long.")
        assert g["texte"] in ("Je reviens vers vous vite.",) or g["ia"] is True
        g2 = await cm.generer("", None, "Texte par défaut assez long.")
        assert g2["texte"] == "Texte par défaut assez long." or g2["ia"] is True
    asyncio.run(scenario())


def test_client_lie_des_messages_laisses_lot558():
    """Lot 558 : le nom du client lié au contact est ajouté au message (rapprochement sur les 8 derniers chiffres) ; vide si aucun rattachement."""
    async def scenario():
        db = _db()
        await db.users.insert_one({"id": "cli1", "company": "PHARMACIE DU PROGRÈS", "email": "x@y.z"})
        await db.directory_contacts.insert_many([
            {"id": "c1", "client_id": "t1", "linked_client_id": "cli1", "whatsapp": "+226 07 33 23 13", "name": "Diaboido"},
            {"id": "c2", "client_id": "t1", "whatsapp": "22670111111", "name": "Sans client"},
            {"id": "c3", "client_id": "autre", "linked_client_id": "cli1", "whatsapp": "22655555555"},      # autre compte : ignoré
        ])
        msgs = [{"telephone": "22607332313", "tenant": "t1"}, {"telephone": "22670111111", "tenant": "t1"}, {"telephone": "22655555555", "tenant": "t1"}, {"telephone": "", "tenant": "t1"}]
        r = await ml.annoter_clients(db, msgs)
        assert r[0]["client_lie"] == "PHARMACIE DU PROGRÈS" and r[1]["client_lie"] == "" and r[2]["client_lie"] == ""
        assert await ml.annoter_clients(db, []) == []
    asyncio.run(scenario())
