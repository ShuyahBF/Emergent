"""Lot 578 — modèles Anthropic retirés (propriétaire, 17/12/2026 : « Erreur génération synthèse… API Anthropic 404 :
model: claude-sonnet-4-5-20250929 was not found. It was retired on 2026-11-30 »).

Un modèle retiré est remplacé juste avant l'appel, d'où qu'il vienne (constante, réglage en base, ancienne page)."""
import asyncio
import pathlib
import re

import ia_client


def test_un_modele_retire_est_remplace_et_les_autres_ne_bougent_pas():
    # L'ancien Sonnet 4.5 (avec ou sans date) devient le Sonnet en service ; un modèle en service reste tel quel
    assert ia_client.modele_actuel("claude-sonnet-4-5-20250929") == ia_client.MODELE_SONNET
    assert ia_client.modele_actuel(" claude-sonnet-4-5 ") == ia_client.MODELE_SONNET
    assert ia_client.modele_actuel("claude-haiku-4-5-20251001") == "claude-haiku-4-5-20251001"
    assert ia_client.modele_actuel("gpt-4o") == "gpt-4o"
    assert ia_client.modele_actuel(None) == ""


def test_aucun_remplacant_n_est_lui_meme_retire():
    # Sinon on remplacerait un modèle mort par un autre modèle mort
    for remplacant in ia_client.MODELES_RETIRES.values():
        assert remplacant not in ia_client.MODELES_RETIRES


def test_llmchat_n_utilise_jamais_un_modele_retire():
    # Modèle par défaut et modèle demandé : le journal de consommation doit noter le modèle réellement appelé
    assert ia_client.LlmChat().model not in ia_client.MODELES_RETIRES
    chat = ia_client.LlmChat().with_model("anthropic", "claude-sonnet-4-5-20250929")
    assert chat.model == ia_client.MODELE_SONNET
    # Un autre fournisseur n'est pas touché
    assert ia_client.LlmChat().with_model("openai", "gpt-4o").model == "gpt-4o"


def test_corps_compatible_remplace_le_modele_et_ote_les_reglages_refuses():
    # Sonnet 5 refuse temperature / top_p / top_k (erreur 400) : ils sont retirés ; la requête d'origine reste intacte
    origine = {"model": "claude-sonnet-4-5-20250929", "max_tokens": 100, "temperature": 0.2, "top_p": 0.9, "messages": []}
    propre = ia_client.corps_compatible(origine)
    assert propre["model"] == ia_client.MODELE_SONNET
    assert "temperature" not in propre and "top_p" not in propre
    assert origine["model"] == "claude-sonnet-4-5-20250929" and origine["temperature"] == 0.2
    # Haiku 4.5 accepte encore ces réglages : on les lui laisse
    haiku = ia_client.corps_compatible({"model": "claude-haiku-4-5-20251001", "temperature": 0.2})
    assert haiku["temperature"] == 0.2


def test_la_requete_envoyee_a_anthropic_porte_le_modele_de_remplacement(monkeypatch):
    # Dernier filet : même un appel direct (avis_claude…) qui passerait un modèle retiré part avec le remplaçant
    envois = []

    class _Reponse:
        status_code = 200

        def json(self):
            return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}

    class _Client:
        async def post(self, url, json=None, headers=None):
            envois.append(json)
            return _Reponse()

        async def aclose(self):
            pass

    monkeypatch.setattr(ia_client, "_nouveau_client_anthropic", lambda cle: _Client())
    rep = asyncio.run(ia_client.requete_anthropic("cle-de-test", {"model": "claude-sonnet-4-5-20250929", "max_tokens": 10,
                                                                 "messages": [{"role": "user", "content": "x"}]}))
    assert rep["content"][0]["text"] == "ok"
    assert envois[0]["model"] == ia_client.MODELE_SONNET


def test_plus_aucun_modele_retire_ecrit_en_dur_dans_le_code():
    # Garde-fou : un identifiant retiré ne doit plus apparaître que dans la table MODELES_RETIRES de ia_client.py
    racine = pathlib.Path(ia_client.__file__).resolve().parent
    motif = re.compile("|".join(re.escape(m) for m in ia_client.MODELES_RETIRES))
    fautifs = []
    for fichier in list(racine.glob("*.py")) + list(racine.glob("routes/*.py")) + list(racine.glob("server_parts/*.py")):
        if fichier.name == "ia_client.py":
            continue
        if motif.search(fichier.read_text(encoding="utf-8", errors="ignore")):
            fautifs.append(fichier.name)
    assert not fautifs, f"Modèle retiré encore écrit en dur dans : {fautifs}"


def test_tarif_de_sonnet_5_dans_le_journal():
    # Sonnet 5 : 2 $ le million de jetons en entrée ; l'ancien Sonnet garde son tarif pour les lignes passées
    from routes import journal_ia as ji
    assert ji.cout_estime("claude-sonnet-5", 1_000_000, 0) == 2.0
    assert ji.cout_estime("claude-sonnet-4-5-20250929", 1_000_000, 0) == 3.0


def test_reponse_courte_de_sonnet_5_sans_reflexion(monkeypatch):
    # Plafond court (700 jetons) : la réflexion est coupée pour ne pas manger la réponse ; plafond long : rien n'est ajouté
    envois = []

    async def _fausse_requete(cle, corps, flux=False):
        envois.append(corps)
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}

    monkeypatch.setattr(ia_client, "requete_anthropic", _fausse_requete)
    messages = [{"role": "user", "parts": [{"type": "text", "text": "x"}]}]
    asyncio.run(ia_client._appel_anthropic("cle", "claude-sonnet-4-5-20250929", "", messages, {"max_tokens": 700}))
    asyncio.run(ia_client._appel_anthropic("cle", ia_client.MODELE_SONNET, "", messages, {"max_tokens": 8000}))
    asyncio.run(ia_client._appel_anthropic("cle", "claude-haiku-4-5-20251001", "", messages, {"max_tokens": 700}))
    assert envois[0]["thinking"] == {"type": "disabled"}
    assert "thinking" not in envois[1] and "thinking" not in envois[2]
