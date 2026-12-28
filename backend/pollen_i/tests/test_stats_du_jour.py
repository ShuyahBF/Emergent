"""Statistiques du jour demandées par SAWALI : signées, en nombres seulement."""
import hashlib
import hmac
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def test_stats_du_jour_signees_et_sans_donnee_personnelle(monkeypatch):
    monkeypatch.setenv("LILUVINE_WA_HMAC", "cle-de-test")
    depot = DepotMemoire()
    maintenant = datetime.now(timezone.utc)
    depot._c()["a"] = {"_id": "a", "identifiant": "awa.badini@gmail.com", "cree_le": maintenant.isoformat()}
    depot._c()["b"] = {"_id": "b", "cree_le": (maintenant - timedelta(days=9)).isoformat()}
    c = TestClient(creer_application(depot))
    # La période arrive avec « Z » : elle doit être comprise comme les dates des fiches
    brut = json.dumps({"type": "stats_du_jour", "debut": (maintenant - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "fin": (maintenant + timedelta(hours=1)).isoformat()})
    ts = str(int(time.time()))
    signature = hmac.new(b"cle-de-test", f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()
    adresse = "/api/webhooks/liluvine-retour"
    assert c.post(adresse, content=brut, headers={"X-Timestamp": ts, "X-Signature": "faux"}).status_code == 401
    r = c.post(adresse, content=brut, headers={"X-Timestamp": ts, "X-Signature": signature})
    assert r.status_code == 200
    assert {i["cle"]: i["valeur"] for i in r.json()["indicateurs"]} == {"comptes": 2, "nouveaux": 1, "suivis": 0, "classes": 0, "teles": 0}
    assert r.json()["deploye_le"] and "awa" not in r.text
