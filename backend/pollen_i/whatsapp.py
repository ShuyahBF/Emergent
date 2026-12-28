"""Envoi de l'invitation au parent par la « Transmission WhatsApp » de Liluvine (SAWALI), requête signée."""
import hashlib
import hmac
import json
import os
import re
import time

import httpx
from fastapi import HTTPException


def normaliser_numero(brut: str):
    """8 chiffres = Burkina Faso (+226) ; sinon numéro international avec « + » ou « 00 ». None si invalide."""
    n = re.sub(r"[\s.\-()]", "", brut or "")
    if n.startswith("00"):
        n = "+" + n[2:]
    if re.fullmatch(r"\d{8}", n):
        return "+226" + n
    if re.fullmatch(r"226\d{8}", n):
        return "+" + n
    return n if re.fullmatch(r"\+\d{10,15}", n) else (("+" + n) if re.fullmatch(r"\d{10,15}", n) else None)


def retour_authentique(brut: bytes, horodatage: str, signature: str) -> bool:
    """Vrai si le message vient bien de SAWALI (même clé, moins de 5 minutes)."""
    cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
    if not cle or not (horodatage or "").isdigit() or abs(time.time() - int(horodatage)) > 300:
        return False
    attendu = hmac.new(cle.encode(), horodatage.encode() + b"." + brut, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, signature or "")


async def envoyer_invitation(identifiant: str, numero: str, nom: str, lien: str, transport=None):
    cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
    if not cle:
        raise HTTPException(503, "L'envoi par Liluvine n'est pas encore activé. Utilisez « Envoyer le lien moi-même ».")
    # SAWALI envoie son modèle à 2 boutons « Accepter » / « Plus tard » ; le texte sert de résumé
    corps = json.dumps({"id": identifiant, "to": numero, "source": f"Pollen-i — {nom}"[:60],
                        "message": f"Invitation de {nom} à suivre ses trajets", "invitation": {"nom": nom, "lien": lien}},
                       ensure_ascii=False)
    ts = str(int(time.time()))
    entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
               "X-Signature": hmac.new(cle.encode(), f"{ts}.{corps}".encode(), hashlib.sha256).hexdigest()}
    sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=60, transport=transport) as client:
            r = await client.post(f"{sawali}/api/webhook/liluvine-send", content=corps.encode(), headers=entetes)
    except httpx.HTTPError:
        raise HTTPException(502, "Liluvine est injoignable : réessayez dans un instant.")
    if r.status_code == 409:
        raise HTTPException(409, "Ce numéro a demandé à ne plus recevoir de messages.")
    if r.status_code == 429:
        raise HTTPException(429, "Trop de messages envoyés à ce numéro : réessayez plus tard.")
    if r.status_code >= 400:
        raise HTTPException(502, "Liluvine n'a pas pu envoyer le message. Utilisez « Envoyer le lien moi-même ».")


async def envoyer_code(numero: str, code: str, transport=None):
    """Code de connexion du super-administrateur, envoyé par Liluvine (jamais écrit dans un journal)."""
    cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
    if not cle:
        raise HTTPException(503, "L'envoi par Liluvine n'est pas activé.")
    corps = json.dumps({"id": f"polleni-admin-{int(time.time())}", "to": numero, "source": "Pollen-i",
                        "message": f"Code d'administration Pollen-i : {code} (valable 5 minutes)."}, ensure_ascii=False)
    ts = str(int(time.time()))
    entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
               "X-Signature": hmac.new(cle.encode(), f"{ts}.{corps}".encode(), hashlib.sha256).hexdigest()}
    sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=60, transport=transport) as client:
            r = await client.post(f"{sawali}/api/webhook/liluvine-send", content=corps.encode(), headers=entetes)
    except httpx.HTTPError:
        raise HTTPException(502, "Liluvine est injoignable : réessayez dans un instant.")
    if r.status_code >= 400:
        raise HTTPException(502, "Liluvine n'a pas pu envoyer le code.")
