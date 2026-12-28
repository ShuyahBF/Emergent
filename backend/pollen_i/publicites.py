"""Bannières de la régie publicitaire de SAWALI (emplacement « polleni »), relayées à l'application.
La liste est gardée 60 s en mémoire ; aucune donnée de l'apprenant n'est envoyée à la régie."""
import os
import time

import httpx
from fastapi import FastAPI, HTTPException, Request


def monter_publicites(app: FastAPI, transport=None):
    etat = {"annonces": [], "lu": 0.0}
    derniers = {}                                            # (appareil, annonce, type) -> heure

    def sawali() -> str:
        return os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")

    def absolue(a: str) -> str:
        a = (a or "").strip()
        if a.startswith("/api/"):
            return sawali() + a
        if a.startswith("/") and not a.startswith("//"):
            return sawali().replace("://api.", "://", 1) + a
        return a

    async def lire():
        if etat["lu"] and time.monotonic() - etat["lu"] < 60:
            return
        try:
            async with httpx.AsyncClient(timeout=8, transport=transport) as client:
                r = await client.get(f"{sawali()}/api/public/ad-banners/liste", params={"placement": "polleni", "limite": 8})
            r.raise_for_status()
            etat["annonces"] = [
                {"id": str(b["id"]), "image": absolue(b["image_url"]), "url": absolue(b.get("target_url")),
                 "video": b.get("media_kind") == "video", "annonceur": b.get("advertiser_name") or "",
                 "variante": b.get("active_variant") if b.get("active_variant") in ("a", "b") else "a"}
                for b in r.json().get("banners") or [] if b.get("id") and b.get("image_url")]
            etat["lu"] = time.monotonic()
        except Exception:                                    # régie injoignable : on garde l'ancienne liste
            pass

    @app.get("/api/publicites")
    async def lister():
        await lire()
        return {"annonces": etat["annonces"]}

    @app.post("/api/publicites/{id_}/{geste}")
    async def compter(id_: str, geste: str, requete: Request):
        """Une impression par heure et un clic par 10 minutes au plus, pour une même connexion."""
        await lire()
        annonce = next((a for a in etat["annonces"] if a["id"] == id_), None)
        if not annonce or geste not in ("impression", "clic"):
            raise HTTPException(404, "Annonce introuvable")
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        cle, delai = (ip, id_, geste), 3600 if geste == "impression" else 600
        if time.monotonic() - derniers.get(cle, -delai) >= delai:
            if len(derniers) > 20_000:
                derniers.clear()
            derniers[cle] = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=8, transport=transport) as client:
                    await client.post(f"{sawali()}/api/public/ad-banners/{id_}/{'click' if geste == 'clic' else 'impression'}",
                                      params={"variant": annonce["variante"]})
            except httpx.HTTPError:
                pass
        return {"url": annonce["url"]}
