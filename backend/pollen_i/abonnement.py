"""Abonnements et parrainage de l'apprenant, relayés à SAWALI (formules des plateformes).

L'application n'appelle que CE serveur (session du compte en ligne, en-tête X-Jeton). Le serveur signe la requête avec la clé
LILUVINE_WA_HMAC (émetteur « polleni »). Les prix, les points et le paiement (PawaPay) sont tenus par SAWALI : rien n'est gardé ici.
"""
import hashlib
import hmac
import json
import os
import time
from typing import Optional

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field


class Achat(BaseModel):
    formule_id: str = Field(min_length=1, max_length=80)


class Verification(BaseModel):
    deposit_id: str = Field(min_length=8, max_length=80)


class Virement(BaseModel):
    reference: str = Field(min_length=4, max_length=40)
    reference_bancaire: str = Field(min_length=4, max_length=120)


class Code(BaseModel):
    code: str = Field(default="", max_length=20)


def utilisateur(compte: dict) -> dict:
    """Ce que SAWALI reçoit : l'identifiant technique du compte, et le numéro de téléphone s'il sert d'identifiant (pour le paiement)."""
    identifiant = compte.get("identifiant", "")
    return {"id": f"polleni-{compte['_id']}", "nom": "", "telephone": identifiant if identifiant.isdigit() else ""}


def monter_abonnement(app: FastAPI, transport=None) -> None:
    async def relayer(chemin: str, corps: dict) -> dict:
        cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
        if not cle:
            raise HTTPException(503, "Les abonnements ne sont pas encore configurés.")
        brut = json.dumps(corps, ensure_ascii=False)                    # exactement les octets signés
        ts = str(int(time.time()))
        entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
                   "X-Signature": hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()}
        sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=30, transport=transport) as client:
                r = await client.post(f"{sawali}/api/formules-plateformes/{chemin}", content=brut.encode(), headers=entetes)
            reponse = r.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(503, "Service des abonnements injoignable : réessayez dans un instant.")
        if r.status_code >= 400:
            # Les messages destinés à l'apprenant (code inconnu, paiement indisponible…) sont rendus tels quels
            detail = reponse.get("detail") if isinstance(reponse, dict) else None
            if r.status_code in (404, 409, 422, 502, 503) and isinstance(detail, str):
                raise HTTPException(r.status_code, detail)
            raise HTTPException(502, "Le service des abonnements a refusé la demande.")
        return reponse

    async def apprenant(x_jeton: Optional[str]) -> dict:
        return utilisateur(await app.state.compte_de(x_jeton))

    @app.get("/api/abonnement")
    async def catalogue(x_jeton: Optional[str] = Header(None)):
        return await relayer("catalogue", {"utilisateur": await apprenant(x_jeton)})

    @app.post("/api/abonnement/acheter")
    async def acheter(d: Achat, requete: Request, x_jeton: Optional[str] = Header(None)):
        u = await apprenant(x_jeton)
        # Page où PawaPay renvoie l'apprenant après le paiement (toujours en https derrière Render)
        retour = os.environ.get("POLLENI_ADRESSE_PUBLIQUE", "https://api.sawalismartsystems.com/pollen-i").rstrip("/")
        return await relayer("acheter", {"utilisateur": u, "formule_id": d.formule_id, "retour": f"{retour}/abonnement/retour"})

    @app.post("/api/abonnement/verifier")
    async def verifier(d: Verification, x_jeton: Optional[str] = Header(None)):
        return await relayer("achat", {"utilisateur": await apprenant(x_jeton), "deposit_id": d.deposit_id})

    @app.post("/api/abonnement/pispi/demander")
    async def pispi_demander(d: Achat, x_jeton: Optional[str] = Header(None)):
        return await relayer("pispi/demander", {"utilisateur": await apprenant(x_jeton), "formule_id": d.formule_id})

    @app.post("/api/abonnement/pispi/declarer")
    async def pispi_declarer(d: Virement, x_jeton: Optional[str] = Header(None)):
        return await relayer("pispi/declarer", {"utilisateur": await apprenant(x_jeton), "reference": d.reference,
                                                "reference_bancaire": d.reference_bancaire})

    @app.post("/api/abonnement/parrainage")
    async def parrainage(d: Code, x_jeton: Optional[str] = Header(None)):
        return await relayer("parrainage", {"utilisateur": await apprenant(x_jeton), "code": d.code})

    @app.get("/abonnement/retour", response_class=HTMLResponse)
    async def retour():
        return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Pollen-i</title>"
                "<body style='font-family:sans-serif;text-align:center;padding:48px 16px;color:#0A1E3D'>"
                "<h1>Merci</h1><p>Revenez dans Pollen-i : votre abonnement s'affiche dès que le paiement est confirmé.</p>")
