"""Évaluation relayée : requête signée sans l'identifiant du téléphone, quota rendu après un échec."""
import json

import httpx
from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def test_questions_et_quota(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    recus, codes = [], [500, 200]

    def sawali(r):
        if r.url.path.endswith("/droits"):
            return httpx.Response(200, json={"niveau": "", "blocage": False, "essai_jours": 10})
        recus.append((r.url.path, json.loads(r.content)))
        return httpx.Response(codes.pop(0) if codes else 200, json={"questions": [{"question": "Q ?", "attendu": "R"}]})

    c = TestClient(creer_application(DepotMemoire(), httpx.MockTransport(sawali)))
    demande = {"appareil": "a" * 32, "matiere": "SVT", "textes": "La cellule est l'unité de base de tous les êtres vivants."}
    assert c.post("/api/eval/questions", json=demande).status_code == 502          # échec : non compté
    assert c.post("/api/eval/questions", json=demande).json()["reste"] == 9      # 10 questions par semaine, une reçue
    for _ in range(9):
        assert c.post("/api/eval/questions", json=demande).status_code == 200
    assert c.post("/api/eval/questions", json=demande).status_code == 429
    chemin, corps = [r for r in recus if r[0].endswith("/eval/questions")][-1]
    assert chemin == "/api/polleni-plateformes/eval/questions" and "appareil" not in corps and corps["nombre"] == 1
