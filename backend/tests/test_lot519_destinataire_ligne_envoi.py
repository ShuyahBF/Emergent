"""Lot 519 — transmission WA Universelle (partages auRor du 09/12/2026) :
  - un envoi VERS un numéro WhatsApp de la plateforme elle-même est refusé tout de suite, en français (422) ;
  - le refus « (#100) Invalid parameter » de Meta est expliqué en français ;
  - un modèle média dont l'en-tête ne correspond pas (DOCUMENT attendu, IMAGE envoyée) n'est plus réessayé."""
import asyncio
import base64
import hashlib
import hmac
import json
import time

import mongomock_motor
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import routes.liluvine_relais as relais
import routes.liluvine_send_webhook as webhook
from routes.liluvine_emetteurs import make_liluvine_emetteurs_router

PNG = b"\x89PNG\r\n\x1a\n essai"


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _app(reponse_modele=None, reglages=None):
    """Application de test : webhook + fichiers + émetteurs ; faux envois WhatsApp (le modèle répond `reponse_modele`)."""
    db = mongomock_motor.AsyncMongoMockClient()["test_lot519"]
    envois = []

    async def faux_texte(numero, texte, *a, **k):
        envois.append(("texte", numero, texte))
        return {"ok": True, "message_id": f"wamid.{len(envois)}"}

    async def faux_modele(numero, nom, langue, composants):
        envois.append(("modele", numero, nom, composants))
        return (reponse_modele or {}).get(nom) or {"ok": True, "message_id": f"wamid.{len(envois)}"}

    async def faux_media(numero, type_media, *, public_url, caption=None, filename=None):
        envois.append(("media", numero, type_media))
        return {"ok": True, "message_id": "wamid.media"}

    async def admin():
        return {"email": "admin@sawali.test"}

    api = APIRouter(prefix="/api")
    webhook.attach_liluvine_send_webhook_routes(api=api, db=db, wa_send_text=faux_texte, wa_send_template=faux_modele,
                                                wa_send_media=faux_media)
    relais.attach_liluvine_fichiers_route(api=api, db=db)
    api.include_router(make_liluvine_emetteurs_router(db=db, get_current_admin=admin))
    app = FastAPI()
    app.include_router(api)
    _run(db.settings.insert_one({"_id": "global", "public_base_url": "https://sawali.test",
                                 "liluvine_transmission_modele": "transmission_plateformes",
                                 "liluvine_transmission_modele_media": "document_cabinet",
                                 "wa_principal_telephone": "+226 25 65 81 65",
                                 "wa_numeros": [{"id": "999", "libelle": "Ligne ALBARKA", "telephone": "+22660000000"}],
                                 **(reglages or {})}))
    client = TestClient(app)
    cle = client.post("/api/admin/liluvine-emetteurs", json={
        "code": "paiementmobile", "nom": "auRor", "url_retour": "https://auror.test/api/webhooks/liluvine-retour"}).json()["cle"]
    return client, db, envois, cle


def _envoyer(client, cle, corps):
    brut = json.dumps(corps)
    ts = str(int(time.time()))
    sig = hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()
    return client.post("/api/webhook/liluvine-send", content=brut, headers={
        "Content-Type": "application/json", "X-Emetteur": "paiementmobile", "X-Timestamp": ts, "X-Signature": sig})


def _image():
    return {"type": "image", "contenu_base64": base64.b64encode(PNG).decode(), "nom_fichier": "sms-1.png", "mime": "image/png"}


# --- Reconnaissance du numéro de la plateforme (fonction pure) ---
def test_ligne_de_la_plateforme():
    reglages = {"wa_phone_number_id": "111", "wa_principal_telephone": "+226 25 65 81 65",
                "wa_numeros": [{"id": "999", "libelle": "Ligne ALBARKA", "telephone": "60 00 00 00"}]}
    assert "25658165" in webhook.ligne_de_la_plateforme("+22625658165", reglages)
    assert webhook.ligne_de_la_plateforme("+22660000000", reglages).startswith("Ligne ALBARKA")
    assert webhook.ligne_de_la_plateforme("+22670001736", reglages) is None          # numéro ordinaire
    assert webhook.ligne_de_la_plateforme("+22625658165", {}) is None                # numéro de ligne non renseigné : pas reconnu


def test_envoi_vers_le_numero_de_liluvine_refuse_en_francais():
    client, db, envois, cle = _app()
    r = _envoyer(client, cle, {"id": "s1", "to": "+22625658165", "message": "Preuve de paiement"})
    assert r.status_code == 422
    assert "Liluvine lui-même" in r.json()["detail"] and "autre destinataire" in r.json()["detail"]
    assert envois == []                                                              # rien n'est parti chez Meta
    # Même règle pour une ligne ajoutée (ex. celle d'ALBARKA)
    assert _envoyer(client, cle, {"id": "s2", "to": "+22660000000", "message": "x"}).status_code == 422


def test_autre_destinataire_part_normalement():
    client, db, envois, cle = _app()
    r = _envoyer(client, cle, {"id": "s3", "to": "+22670001736", "message": "Preuve de paiement"})
    assert r.status_code == 200, r.text
    assert envois[-1][1] == "+22670001736"


def test_refus_meta_100_explique_en_francais():
    refus = {"ok": False, "error": "(#100) Invalid parameter — Invalid parameter", "error_code": 100}
    client, db, envois, cle = _app(reponse_modele={"transmission_plateformes": refus})
    r = _envoyer(client, cle, {"id": "s4", "to": "+22670009999", "message": "Preuve"})
    assert r.status_code == 502
    detail = r.json()["detail"]
    assert "WhatsApp refuse le destinataire +22670009999" in detail and "numéro d'envoi de Liluvine" in detail


def test_modele_media_incompatible_ecarte_ensuite():
    webhook._MODELES_MEDIA_INCOMPATIBLES.clear()
    refus = {"ok": False, "error": "(#132012) Parameter format does not match", "error_code": 132012,
             "error_details": "header: Format mismatch, expected DOCUMENT, received IMAGE"}
    client, db, envois, cle = _app(reponse_modele={"document_cabinet": refus})
    # 1er envoi d'image : le modèle média est essayé, refusé, puis le lien de téléchargement part par le modèle texte
    r = _envoyer(client, cle, {"id": "i1", "to": "+22670001736", "message": "Preuve", "media": _image()})
    assert r.status_code == 200, r.text
    assert r.json()["media_mode"] == "lien"
    assert [e[2] for e in envois if e[0] == "modele"] == ["document_cabinet", "transmission_plateformes"]
    assert not webhook.modele_media_compatible("document_cabinet", "image")
    assert webhook.modele_media_compatible("document_cabinet", "document")         # un PDF reste envoyé par ce modèle
    # 2e envoi d'image : le modèle média n'est plus essayé
    envois.clear()
    r = _envoyer(client, cle, {"id": "i2", "to": "+22670001736", "message": "Preuve", "media": _image()})
    assert r.status_code == 200, r.text
    assert [e[2] for e in envois if e[0] == "modele"] == ["transmission_plateformes"]
    webhook._MODELES_MEDIA_INCOMPATIBLES.clear()


# --- Lot 520 : message long découpé par SAWALI selon le mode (modèle : 900 caractères ; texte libre : 4 096) ---
def test_decouper_message_entre_paragraphes():
    sms = [f"{i}) OrangeMoney · 04/12/2026\n« Votre paiement de {i} 000 FCFA " + "a" * 150 + " »" for i in range(1, 8)]
    texte = "🧾 Preuve de paiement n° SMP-2026-000006\n\n" + "\n\n".join(sms)
    morceaux = webhook.decouper_message(texte, 900)
    assert len(morceaux) >= 2 and all(len(m) <= 900 for m in morceaux)
    assert morceaux[0].startswith("(1/") and morceaux[-1].startswith(f"({len(morceaux)}/")
    tout = " ".join(morceaux)
    assert all(f"{i}) OrangeMoney" in tout for i in range(1, 8))                # rien n'est perdu
    assert not any(m.split(") ", 1)[1].startswith("«") for m in morceaux)       # coupe entre deux SMS, pas au milieu
    assert webhook.decouper_message("court", 900) == ["court"]                    # message court : inchangé
    assert all(len(m) <= 900 for m in webhook.decouper_message("x" * 2500, 900))  # aucun séparateur : coupe nette


def test_message_long_en_plusieurs_modeles_dans_l_ordre():
    client, db, envois, cle = _app()
    texte = "\n\n".join(f"{i}) SMS " + "b" * 300 for i in range(1, 7))           # ≈ 1 900 caractères
    r = _envoyer(client, cle, {"id": "long1", "to": "+22670001736", "message": texte})
    assert r.status_code == 200, r.text
    parties = [e[3][0]["parameters"][2]["text"] for e in envois if e[0] == "modele"]
    assert len(parties) == 3 and parties[0].startswith("(1/3)") and parties[2].startswith("(3/3)")
    assert r.json()["message_id"] == "wamid.1"                                     # le 1er envoi sert au suivi de réception


def test_message_long_un_echec_arrete_la_suite():
    refus = {"ok": False, "error": "(#131049) healthy ecosystem engagement", "error_code": 131049}
    client, db, envois, cle = _app(reponse_modele={"transmission_plateformes": refus})
    r = _envoyer(client, cle, {"id": "long2", "to": "+22670001736", "message": "c" * 2000})
    assert r.status_code == 502 and len([e for e in envois if e[0] == "modele"]) == 1
