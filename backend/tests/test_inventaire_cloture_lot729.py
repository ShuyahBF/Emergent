# Lot 729 — clôture d'un inventaire : PDF, liens au super-administrateur et au responsable, code WhatsApp, galerie, documents (aucun réseau).
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402
from PIL import Image  # noqa: E402

from routes import inventaire_wa as R  # noqa: E402
from routes.inventaire_rapports import setup_inventaire_rapports_routes  # noqa: E402
from tests.test_inventaire_wa_lot722 import JSON, _l  # noqa: E402


def test_cloture_lien_code_galerie_et_documents(monkeypatch):
    import json
    import time
    monkeypatch.setenv("JWT_SECRET", "cle-d-essai-sans-valeur")
    liens, codes = [], []

    async def lien(numero, texte):
        liens.append((numero, texte))
        return True

    async def code(numero, valeur):
        codes.append((numero, valeur))
        return True

    async def lire(images, nom):
        return [{"lignes": [_l(1, "ALPHA 500", sv=5)]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    qui = lambda: {"role": "admin", "email": "a@b.c"}
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=qui, wa_send_text=None, lire_pages=lire)
    setup_inventaire_rapports_routes(db=db, api=api, get_current_user=qui, interne=R.INTERNE, envoyer_lien=lien, envoyer_code=code)
    app.include_router(api)
    with TestClient(app) as client:
        client.portal.call(db.users.insert_one, {"email": "admin@sawalismartsystems.com", "whatsapp": "+226 70 00 00 09"})
        cid = client.post("/api/admin/inventaire-wa", data={"nom": "WDD <essai>", "correspondants": "70000001 ; Awa", "responsable": "70000002 ; BADINI Awa"},
                          files={"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}).json()["id"]
        image = io.BytesIO()
        Image.new("RGB", (60, 80), "white").save(image, "JPEG")
        client.portal.call(db.inventaire_wa_photos.insert_one, {"id": "p1", "campagne": cid, "rang": 1, "numero": "22670000001", "nom": "Awa", "mime": "image/jpeg",
                                                                "contenu": image.getvalue(), "etat": "lue", "ecartee": False, "recue_le": "2027-01-02T14:00:00+00:00",
                                                                "lue_le": "x", "pages": [{"lignes": [_l(1, "ALPHA 500", sv=5)]}]})
        assert client.put(f"/api/admin/inventaire-wa/{cid}", json={"ouverte": False}).status_code == 200
        for _ in range(100):
            docs = client.get(f"/api/admin/inventaire-wa/{cid}/documents").json()
            if docs["cloture_etat"] == "prete":
                break
            time.sleep(0.05)
        assert docs["cloture_etat"] == "prete" and sorted(n for n, _ in liens) == ["22670000002", "22670000009"]
        # Lot 740 : le numéro du super-administrateur se saisit dans le module et passe avant la fiche du compte
        assert client.put("/api/admin/inventaire-wa-super-admin", json={"numero": "12"}).status_code == 400
        assert client.put("/api/admin/inventaire-wa-super-admin", json={"numero": "71 22 33 44"}).json() == {"numero": "22671223344"}
        assert client.get(f"/api/admin/inventaire-wa/{cid}/documents").json()["super_admin_numero"] == "22671223344"
        assert client.put("/api/admin/inventaire-wa-super-admin", json={"numero": ""}).status_code == 200
        jeton = liens[0][1].split("/inventaire/")[1].split(" ")[0]
        base = f"/api/public/inventaire/{jeton}"
        assert client.get(base).json()["nom"] == "WDD <essai>" and client.get(base + "x").status_code == 404
        assert client.get(base + "/contenu").status_code == 401
        # Un numéro non autorisé obtient la même réponse mais aucun code
        assert client.post(base + "/code", json={"telephone": "70000001"}).json() == {"envoye": True}
        assert client.post(base + "/code", json={"telephone": "70000002"}).json() == {"envoye": True}
        for _ in range(100):
            if codes:
                break
            time.sleep(0.02)
        assert [n for n, _ in codes] == ["22670000002"]
        faux = "000000" if codes[0][1] != "000000" else "000001"
        assert client.post(base + "/verification", json={"telephone": "70000002", "code": faux}).status_code == 401
        session = client.post(base + "/verification", json={"telephone": "70000002", "code": codes[0][1]}).json()["session"]
        h = {"X-Inventaire-Session": session}
        client.post(f"/api/admin/inventaire-wa/{cid}/documents", data={"type": "aizenta_pdf"}, files={"fichier": ("INV662.pdf", b"%PDF-aizenta", "application/pdf")})
        contenu = client.get(base + "/contenu", headers=h).json()
        assert [p["id"] for p in contenu["photos"]] == ["p1"] and contenu["photos"][0]["vignette"]
        assert [d["fichier"] for d in contenu["documents"]] == ["pointage.pdf", "INV662.pdf"]
        assert client.get(base + "/photos/p1", headers=h).json()["pages"]
        assert client.get(base + "/documents/pointage", headers=h).content.startswith(b"%PDF")
        aizenta = contenu["documents"][1]["id"]
        assert client.get(base + f"/documents/{aizenta}", headers=h).content == b"%PDF-aizenta"      # rendu tel quel
        # Accès coupé puis lien renvoyé : l'ancien lien ne revit pas
        client.post(f"/api/admin/inventaire-wa/{cid}/revoquer")
        assert client.get(base + "/contenu", headers=h).status_code == 410
        time.sleep(1.1)
        client.post(f"/api/admin/inventaire-wa/{cid}/lien")
        assert client.get(base).status_code == 410
