"""Lot 527 — Claude appelé en HTTP direct (sans le SDK `anthropic`, ~41 Mo de mémoire en moins).

Vérifie : aucun import du SDK, en-têtes et corps de la requête, nouvelles tentatives sur erreur
passagère seulement, flux SSE reconstitué, et l'avis Claude (outils) sur le nouveau format dict.
"""
import asyncio
import json
import os
import subprocess
import sys

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ia_client  # noqa: E402

DOSSIER_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _reponse(texte="Bonjour", tin=10, tout=3):
    """Réponse JSON type de l'API Messages."""
    return {"content": [{"type": "text", "text": texte}], "stop_reason": "end_turn",
            "usage": {"input_tokens": tin, "output_tokens": tout}}


@pytest.fixture()
def api(monkeypatch):
    """Transport simulé : `api.statuts` donne le statut de chaque appel successif (200 par défaut)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-527")
    monkeypatch.setattr(ia_client, "_delai_avant_reessai", lambda essai, reponse=None: 0)   # pas d'attente en test

    class Api:
        statuts: list = []
        requetes: list = []
        entetes: list = []

        def __call__(self, requete):
            self.requetes.append(json.loads(requete.content))
            self.entetes.append(dict(requete.headers))
            statut = self.statuts.pop(0) if self.statuts else 200
            if statut != 200:
                return httpx.Response(statut, json={"type": "error", "error": {"message": f"panne {statut}"}})
            return httpx.Response(200, json=_reponse())

    a = Api()
    a.statuts, a.requetes, a.entetes = [], [], []
    monkeypatch.setattr(ia_client, "_nouveau_client_anthropic",
                        lambda cle: httpx.AsyncClient(transport=httpx.MockTransport(a)))
    return a


def test_le_sdk_anthropic_n_est_jamais_importe():
    """Dans un processus neuf : un appel complet via LlmChat ne charge pas le module `anthropic`."""
    code = r'''
import sys, httpx, asyncio, os
os.environ["ANTHROPIC_API_KEY"] = "sk-test"
import ia_client
rep = {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}
ia_client._nouveau_client_anthropic = lambda cle: httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=rep)))
chat = ia_client.LlmChat("", "s", "S").with_model("anthropic", "claude-haiku-4-5")
assert asyncio.run(chat.send_message(ia_client.UserMessage(text="x"))) == "ok"
import routes.avis_claude
print("anthropic" in sys.modules)
'''
    sortie = subprocess.run([sys.executable, "-c", code], cwd=DOSSIER_BACKEND, capture_output=True, text=True,
                            timeout=120)
    assert sortie.returncode == 0, sortie.stderr[-2000:]
    assert sortie.stdout.strip().splitlines()[-1] == "False"


def test_entetes_et_corps(api):
    rep = asyncio.run(ia_client.requete_anthropic("sk-ant-test-527", {"model": "m", "max_tokens": 5, "messages": []}))
    assert rep["content"][0]["text"] == "Bonjour"
    assert api.entetes[0]["x-api-key"] == "sk-ant-test-527"
    assert api.entetes[0]["anthropic-version"] == ia_client.VERSION_API_ANTHROPIC
    assert api.requetes[0] == {"model": "m", "max_tokens": 5, "messages": []}   # pas de champ « stream »


def test_reessai_sur_erreur_passagere_puis_succes(api):
    api.statuts = [529, 503]
    rep = asyncio.run(ia_client.requete_anthropic("k", {"model": "m", "max_tokens": 5, "messages": []}))
    assert rep["usage"]["input_tokens"] == 10 and len(api.requetes) == 3


def test_abandon_apres_les_reessais_et_pas_de_reessai_sur_400(api):
    api.statuts = [500, 500, 500]
    with pytest.raises(ia_client.ErreurApiAnthropic, match="500 : panne 500"):
        asyncio.run(ia_client.requete_anthropic("k", {"model": "m", "max_tokens": 5, "messages": []}))
    assert len(api.requetes) == 1 + ia_client.REESSAIS_ANTHROPIC
    api.requetes.clear()
    api.statuts = [400]
    with pytest.raises(ia_client.ErreurApiAnthropic, match="400"):
        asyncio.run(ia_client.requete_anthropic("k", {"model": "m", "max_tokens": 5, "messages": []}))
    assert len(api.requetes) == 1                                  # erreur définitive : pas de nouvelle tentative


def test_erreur_api_devient_chaterror_pour_les_appelants(api):
    api.statuts = [401]
    chat = ia_client.LlmChat("", "s", "S")
    with pytest.raises(ia_client.ChatError, match="Échec de l'appel IA.*401"):
        asyncio.run(chat.send_message(ia_client.UserMessage(text="x")))


def test_flux_sse_reconstitue_et_erreur_dans_le_flux():
    lignes = [
        "event: message_start",
        'data: {"type":"message_start","message":{"usage":{"input_tokens":77,"output_tokens":1}}}',
        "",
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Bon"}}',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"jour"}}',
        'data: {"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":9}}',
    ]
    rep = ia_client._lire_flux_sse(lignes)
    assert rep["content"] == [{"type": "text", "text": "Bonjour"}]
    assert rep["stop_reason"] == "max_tokens" and rep["usage"] == {"input_tokens": 77, "output_tokens": 9}
    with pytest.raises(ia_client.ErreurApiAnthropic, match="surchargé"):
        ia_client._lire_flux_sse(['data: {"type":"error","error":{"message":"surchargé"}}'])
