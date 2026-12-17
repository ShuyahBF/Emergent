"""Lot 579 — réponses WhatsApp courtes et sur le sujet : prompt WhatsApp dédié, contexte ciblé, une seule question, messages en rafale."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from routes import liluvine_pro as P  # noqa: E402
from routes import liluvine_wa_autoreply as L  # noqa: E402
from routes import wa_main_humaine as M  # noqa: E402


def test_un_salut_ou_un_remerciement_ne_recoit_aucun_contexte_metier():
    for t in ("Bonjour", "merci beaucoup !", "Ok", "d'accord, merci", "Bonne journée", "super"):
        assert L.message_sans_contexte(t) is True, t
    # une vraie demande (même courte) garde le contexte
    for t in ("ok pour le tarif", "Merci, et le prix ?", "Koloko", "bonjour j'ai un souci avec la caisse", "2", ""):
        assert L.message_sans_contexte(t) is False, t


def test_une_seule_question_par_message():
    assert L.une_seule_question("Bonjour. Quel logiciel ? Et depuis quand ? Dites-moi.") == "Bonjour. Quel logiciel ? Dites-moi."
    # texte sans plusieurs questions : rendu tel quel
    assert L.une_seule_question("Votre demande est notée.") == "Votre demande est notée."
    assert L.une_seule_question("Quel logiciel ?") == "Quel logiciel ?"
    # options numérotées : jamais touchées ; seule la question en trop disparaît
    t = "Choisissez :\n1. Caisse ?\n2. Stock ?\nQuel est votre choix ? Et votre nom ?"
    assert L.une_seule_question(t) == "Choisissez :\n1. Caisse ?\n2. Stock ?\nQuel est votre choix ?"
    # réponse en plusieurs messages : une question par message
    assert L.une_seule_question("A ?===MESSAGE===B ? C ?") == "A ?===MESSAGE===B ?"


def test_prompt_whatsapp_court_sans_toucher_au_chat_web():
    class Users:
        def __init__(self, doc): self.doc = doc
        async def find_one(self, *a, **k): return self.doc

    class Db:
        def __init__(self, doc): self.users = Users(doc)
        # consignes du moment : pas de collection → lecture vide
        def __getattr__(self, nom): raise AttributeError(nom)

    async def lire(doc, wa):
        # `pour_prompt` (consignes du moment) ne lève jamais d'exception : on la neutralise
        import consignes_liluvine
        async def vide(*a, **k): return ""
        ancien = consignes_liluvine.pour_prompt
        consignes_liluvine.pour_prompt = vide
        try:
            return await P._resolve_base_system_prompt(Db(doc), "u1", pour_whatsapp=wa)
        finally:
            consignes_liluvine.pour_prompt = ancien

    assert asyncio.run(lire({}, True)) == P.DEFAULT_WA_BASE_PROMPT                  # WhatsApp : prompt court
    assert asyncio.run(lire({}, False)) == P.SYSTEM_MESSAGE                         # chat web : inchangé
    assert asyncio.run(lire({"liluvine_pro_system_prompt": "Mon prompt"}, True)) == "Mon prompt"   # le prompt du client prime
    assert "UNE question" in P.DEFAULT_WA_BASE_PROMPT and "1 à 3 phrases" in P.DEFAULT_WA_BASE_PROMPT
    assert "UNE question" in P.DEFAULT_WA_CONSIGNES_CONVERSATION


def test_regroupement_des_rafales_pur():
    assert M.regrouper_rafale(["Bonjour", "", "J'ai un souci", "!garde", "avec la caisse"]) == "Bonjour\nJ'ai un souci\navec la caisse"
    assert len(M.regrouper_rafale(["x" * 600, "y" * 600])) <= M.RAFALE_MAX_CARACTERES
    assert M.rafale_active({}) is True and M.rafale_active({"wa_rafale_regroupee": False}) is False
    # le réglage existant garde exactement ses clés (test du lot 343)
    assert set(M.reglages_main_humaine({})) == {"actif", "delai", "fenetre_min"}


class _Curseur:
    def __init__(self, docs): self.docs = docs
    def sort(self, cle, sens): self.docs = sorted(self.docs, key=lambda d: d.get(cle) or "", reverse=sens < 0); return self
    async def to_list(self, n): return self.docs[:n]


class _Coll:
    def __init__(self, docs): self.docs = docs
    def _ok(self, d, f):
        for k, v in f.items():
            if isinstance(v, dict) and "$gt" in v:
                if not str(d.get(k) or "") > str(v["$gt"]): return False
            elif d.get(k) != v: return False
        return True
    async def find_one(self, f, proj=None, sort=None):
        r = [d for d in self.docs if self._ok(d, f)]
        if sort: r = sorted(r, key=lambda d: d.get(sort[0][0]) or "", reverse=sort[0][1] < 0)
        return r[0] if r else None
    def find(self, f, proj=None): return _Curseur([d for d in self.docs if self._ok(d, f)])


class _Db:
    def __init__(self, docs):
        self.whatsapp_messages = _Coll(docs)
        self.liluvine_wa_autoreply_log = type("J", (), {"insert_one": staticmethod(lambda d: asyncio.sleep(0))})()


def _msg(heure, corps, direction="inbound"):
    return {"phone_digits": "22670112233", "direction": direction, "body": corps, "created_at": f"2026-12-17T10:00:{heure:02d}", "message_type": "text"}


def test_seul_le_dernier_message_d_une_rafale_repond_avec_tout_le_texte(monkeypatch):
    docs = [_msg(1, "Bonjour"), _msg(3, "J'ai un souci"), _msg(5, "avec la caisse")]
    db = _Db(docs)

    async def toujours_ok(*a, **k): return {"ok": True, "reason": "aucun_humain"}
    monkeypatch.setattr(M, "controler", toujours_ok)
    envois = []

    async def executer_pour(doc):
        envois.append(doc["body"])
        return {"ok": True}

    async def jouer(doc):
        await M._apres_delai(db, delai=0, inbound_doc=doc, scope_uid="u1", fenetre_min=30, rafale=True,
                             executer=lambda: executer_pour(doc))

    async def tout():
        for d in docs:
            await jouer({**d, "from": "22670112233"})

    asyncio.run(tout())
    assert envois == ["Bonjour\nJ'ai un souci\navec la caisse"]       # un seul envoi, avec la rafale entière


def test_message_isole_ou_rafale_coupee_comportement_inchange(monkeypatch):
    async def toujours_ok(*a, **k): return {"ok": True}
    monkeypatch.setattr(M, "controler", toujours_ok)
    envois = []

    async def executer_pour(doc):
        envois.append(doc["body"]); return {"ok": True}

    # réponse déjà envoyée entre deux messages : seul le message suivant compte
    docs = [_msg(1, "Ancien"), _msg(2, "Réponse de Liluvine", "outbound"), _msg(5, "Nouveau")]
    doc = {**docs[2], "from": "22670112233"}
    asyncio.run(M._apres_delai(_Db(docs), delai=0, inbound_doc=doc, scope_uid="u1", fenetre_min=30, rafale=True, executer=lambda: executer_pour(doc)))
    assert envois == ["Nouveau"]
    # réglage coupé : on répond à chaque message, comme avant
    envois.clear()
    docs2 = [_msg(1, "A"), _msg(2, "B")]
    d1 = {**docs2[0], "from": "22670112233"}
    asyncio.run(M._apres_delai(_Db(docs2), delai=0, inbound_doc=d1, scope_uid="u1", fenetre_min=30, rafale=False, executer=lambda: executer_pour(d1)))
    assert envois == ["A"]
