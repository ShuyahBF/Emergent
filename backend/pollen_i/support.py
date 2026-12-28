"""Discussion avec le support SAWALI (reprise de auRor, lot 24) : page d'ouverture et écrans de Pollen-i.

  - l'application n'appelle que CE serveur, qui relaie à SAWALI une requête SIGNÉE (même clé LILUVINE_WA_HMAC) ;
  - la route est publique : on peut écrire sans compte, avec un numéro de téléphone obligatoire ;
  - « visiteur » est un identifiant ALÉATOIRE gardé sur le téléphone : lui seul permet de relire la discussion ;
  - textes seuls, limite par adresse IP, rien n'est gardé ni journalisé ici.
Côté SAWALI, le support s'active dans Paramètres → « Support des plateformes web » (émetteur « polleni »).
"""
import hashlib
import hmac
import json
import os
import time
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .whatsapp import normaliser_numero

APPELS_PAR_MINUTE = 120         # la fenêtre ouverte relit le fil toutes les 5 secondes


class Identifiant(BaseModel):
    visiteur: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    nom: str = Field("", max_length=80)


class Message(Identifiant):
    texte: str = Field(min_length=1, max_length=2000)
    contact: str = Field("", max_length=30)     # téléphone : le support répond aussi par là
    connecte: bool = False                      # profil ouvert dans l'application (indication, non vérifiée)


class Fil(Identifiant):
    depuis: Optional[str] = Field(None, max_length=40)
    marquer_lu: bool = True                     # faux : simple comptage (fenêtre fermée)


def identite(v: Identifiant, contact: str = "", connecte: bool = False) -> dict:
    return {"id": f"polleni-{v.visiteur}", "nom": v.nom.strip() or "Visiteur", "role": "apprenant" if connecte else "visiteur",
            "contexte": "Pollen-i" if connecte else "Pollen-i (page d'ouverture)", "email": "", "telephone": contact}


def monter_support(app, transport=None) -> None:
    router = APIRouter(prefix="/api/support")
    appels = {}                                 # adresse -> heures des appels de la dernière minute

    def limiter(requete: Request) -> None:
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        recents = [t for t in appels.get(ip, []) if time.time() - t < 60]
        if len(recents) >= APPELS_PAR_MINUTE:
            raise HTTPException(429, "Trop de demandes : réessayez dans une minute.")
        appels[ip] = recents + [time.time()]

    async def relayer(chemin: str, corps: dict) -> dict:
        cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
        if not cle:
            raise HTTPException(503, "Le support n'est pas encore configuré.")
        # Ce sont exactement ces octets qui sont signés et envoyés
        brut = json.dumps(corps, ensure_ascii=False)
        ts = str(int(time.time()))
        entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
                   "X-Signature": hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()}
        sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=15, transport=transport) as client:
                r = await client.post(f"{sawali}/api{chemin}", content=brut.encode(), headers=entetes)
        except httpx.HTTPError:
            raise HTTPException(503, "Support SAWALI injoignable : réessayez dans un instant.")
        if r.status_code == 403:
            raise HTTPException(503, "Le support n'est pas encore activé pour Pollen-i.")
        if r.status_code >= 400:
            raise HTTPException(502, "Le support SAWALI a refusé la demande.")
        try:
            return r.json()
        except ValueError:
            raise HTTPException(502, "Réponse illisible du support SAWALI.")

    @router.get("/etat")
    async def etat(requete: Request):
        limiter(requete)
        return {"actif": bool(os.environ.get("LILUVINE_WA_HMAC", "").strip())}

    @router.post("/messages")
    async def envoyer(m: Message, requete: Request):
        limiter(requete)
        texte = m.texte.strip()
        if not texte:
            raise HTTPException(422, "Message vide.")
        numero = normaliser_numero(m.contact)
        if not numero and not m.connecte:
            raise HTTPException(422, "Numéro invalide : 8 chiffres au Burkina Faso (ex. 70 00 00 00).")
        return await relayer("/support-plateforme/messages", {"utilisateur": identite(m, numero or "", m.connecte), "texte": texte})

    @router.post("/fil")
    async def fil(f: Fil, requete: Request):
        limiter(requete)
        corps = {"utilisateur": identite(f), "marquer_lu": f.marquer_lu}
        if f.depuis:
            corps["depuis"] = f.depuis
        return await relayer("/support-plateforme/fil", corps)

    app.include_router(router)
