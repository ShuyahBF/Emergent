"""Actualités : lecture d'un flux, passage quotidien en arrière-plan, repli sans IA."""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient

from pollen_i import presse
from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application

FLUX = """<?xml version="1.0"?><rss version="2.0"><channel><item><title>Un titre d'essai</title>
<link>https://exemple.test/a1</link><description>Première phrase. Deuxième phrase. Troisième.</description>
<enclosure url="https://exemple.test/photo-1200x800.jpg" type="image/jpeg"/></item></channel></rss>"""


def test_flux_image_et_repli():
    a = presse.lire_flux(FLUX)[0]
    assert a["image"].endswith(".jpg") and presse.resume_de_repli(a["texte"]) == "Première phrase. Deuxième phrase."


def test_passage_du_une_fois_par_jour():
    midi = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
    assert presse.est_du(None, midi)
    assert presse.est_du({"maj_le": "2026-12-26T06:05:00+00:00"}, midi)
    assert not presse.est_du({"maj_le": "2026-12-27T06:05:00+00:00"}, midi)
    assert not presse.est_du({"maj_le": "2026-12-26T06:05:00+00:00"}, midi.replace(hour=5))


def test_route_repond_tout_de_suite_puis_sert_le_passage(monkeypatch):
    monkeypatch.setattr(presse, "_controle_hote", False)
    monkeypatch.setattr(presse, "_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, text=FLUX, headers={"content-type": "application/rss+xml"})))
    monkeypatch.delenv("LILUVINE_WA_HMAC", raising=False)       # sans IA : début de l'article
    depot = DepotMemoire()
    with TestClient(creer_application(depot)) as c:
        assert c.get("/api/presse").json()["articles"] == []   # la première réponse n'attend pas la collecte
        for _ in range(100):
            if depot.presse:
                break
            time.sleep(0.05)                                    # laisse la collecte avancer
        a = c.get("/api/presse").json()["articles"][0]
    assert a["resume"].startswith("Première phrase") and not a["ia"] and not a["traduit"]
