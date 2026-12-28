"""Lecture d'une page de cours (OCR) : l'application envoie la photo, SAWALI (IA de vision) rend le texte.

La photo n'est gardée nulle part : elle passe en mémoire et elle est oubliée. Deux plafonds limitent le coût :
par téléphone et par mois (OCR_PAGES_PAR_MOIS) et pour tout le serveur et par jour (OCR_PAGES_PAR_JOUR).
(Équivalent WinDev : une procédure serveur appelée par l'application, avec un compteur dans un fichier.)"""
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field


class Page(BaseModel):
    appareil: str = Field(pattern=r"^[a-f0-9]{32}$")            # identifiant tiré au hasard à l'installation
    image: str = Field(min_length=100, max_length=3_000_000)    # JPEG en base64


def monter_ocr(app, base, transport=None):
    @app.post("/api/ocr")
    async def lire_page(page: Page):
        cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
        if not cle:
            raise HTTPException(503, "La lecture des pages n'est pas encore activée.")
        depot = await base()
        maintenant = datetime.now(timezone.utc)
        mois_maxi = int(os.environ.get("OCR_PAGES_PAR_MOIS", "100"))
        compteurs = [(f"mois:{maintenant:%Y-%m}:{page.appareil}", mois_maxi, maintenant + timedelta(days=40),
                      f"Limite de {mois_maxi} pages ce mois atteinte."),
                     (f"jour:{maintenant:%Y-%m-%d}", int(os.environ.get("OCR_PAGES_PAR_JOUR", "300")), maintenant + timedelta(days=2),
                      "Trop de lectures aujourd'hui : réessayez demain.")]
        pris = []                                                # à rendre si la lecture échoue
        rang = 0
        for nom, maxi, expire, refus in compteurs:
            n = await depot.compter(nom, maxi, expire)
            if not n:
                for p in pris:
                    await depot.rendre(p)
                raise HTTPException(429, refus)
            pris.append(nom)
            rang = rang or n
        corps = json.dumps({"image": page.image})
        ts = str(int(time.time()))
        entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
                   "X-Signature": hmac.new(cle.encode(), f"{ts}.{corps}".encode(), hashlib.sha256).hexdigest()}
        sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=90, transport=transport) as client:
                r = await client.post(f"{sawali}/api/polleni-plateformes/ocr", content=corps.encode(), headers=entetes)
            r.raise_for_status()
            texte = str(r.json()["texte"])
        except (httpx.HTTPError, ValueError, KeyError):
            for p in pris:
                await depot.rendre(p)
            raise HTTPException(502, "La lecture a échoué : réessayez dans un instant.")
        return {"texte": texte, "reste": max(0, mois_maxi - rang)}
