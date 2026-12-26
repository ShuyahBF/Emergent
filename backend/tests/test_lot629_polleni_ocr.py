"""Lot 629 — lecture d'une page (requête signée, réservée à Pollen-i, IA simulée) et nom en gras dans l'invitation."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "sawali_test_lot629")
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import routes.formules_plateformes as fp  # noqa: E402
import routes.invitation_suivi as inv  # noqa: E402
import routes.polleni_ocr as po  # noqa: E402

CLE = "cle-de-test"


def test_nom_en_gras_au_dessus_du_lien():
    texte, _ = inv.message_libre_invitation("BADINI Awa", "https://p.test/suivre#a", "polleni", "1")
    assert "👤 *BADINI Awa*\nhttps://p.test/suivre#a" in texte
    assert inv.composants_invitation("BADINI Awa", "https://p.test/x", "polleni", "1")[0]["parameters"][0]["text"] == "*BADINI Awa*"


def test_lecture_signee_reservee_a_polleni():
    db = mongomock_motor.AsyncMongoMockClient()["test"]

    async def faux(image):
        return "Chapitre 1 : les fonctions"

    po._lecteur = faux
    api = APIRouter(prefix="/api")
    formules = fp.make_formules_plateformes(db=db, get_super_admin=lambda: {}, hooks_apres_paiement=[],
                                            pawapay={"jeton": lambda s: None, "hotes": {"sandbox": ""}, "devise": lambda p: "XOF"})
    api.include_router(po.make_polleni_ocr(db=db, outils=formules.outils))
    app = FastAPI()
    app.include_router(api)
    with TestClient(app) as c:
        for code in ("polleni", "autre"):
            c.portal.call(db.liluvine_emetteurs.insert_one, {"code": code, "nom": code, "secret": CLE, "actif": True})

        def appel(code):
            brut = json.dumps({"image": "A" * 200})
            ts = str(int(time.time()))
            h = {"X-Emetteur": code, "X-Timestamp": ts, "X-Signature": hmac.new(CLE.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()}
            return c.post("/api/polleni-plateformes/ocr", content=brut, headers=h)

        assert appel("polleni").json() == {"texte": "Chapitre 1 : les fonctions"}
        assert appel("autre").status_code == 403
    po._lecteur = None
