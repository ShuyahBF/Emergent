"""Lot 696 — relais des mises à jour de ShuMaint quand un poste n'arrive pas à joindre GitHub (constat : XERVEUR, 31/12/2026).

SAWALI lit le dépôt PUBLIC « ShuyahBF/ShuMaint-MAJ » et relaie la fiche de version et les fichiers du programme.
Sécurité : aucune adresse ne vient de l'appelant (version au format N.N.N et nom parmi les trois fichiers connus), fichiers déjà publics,
volume plafonné par adresse IP ; ShuMaint vérifie ensuite l'empreinte et la signature de ce qu'il reçoit.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import re
import time
import zipfile
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

RACINE = "https://raw.githubusercontent.com/ShuyahBF/ShuMaint-MAJ/main"
FICHIERS_PERMIS = ("ShuMaint.exe", "ShuMaint.exe.config", "ShuMaint.Logique.dll")
OCTETS_PAR_HEURE = 100 * 1024 * 1024
TAILLE_MAX = 20 * 1024 * 1024


def lire_fiche(texte: str) -> Tuple[str, Dict[str, str]]:
    """version.txt → (version, {nom: empreinte SHA-256}) des seuls fichiers permis."""
    version, fichiers = "", {}
    for ligne in texte.splitlines():
        if ligne.startswith("version="):
            version = ligne[8:].strip()
        elif ligne.startswith("fichier="):
            morceaux = ligne[8:].split("|")
            if len(morceaux) == 3 and morceaux[0] in FICHIERS_PERMIS:
                fichiers[morceaux[0]] = morceaux[2].strip().lower()
    return version, fichiers


def fabriquer_zip(fichiers: Dict[str, bytes], empreintes: Dict[str, str]) -> bytes:
    """Archive du programme ; un fichier dont l'empreinte ne correspond pas à la fiche fait tout refuser."""
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as archive:
        for nom, contenu in fichiers.items():
            if hashlib.sha256(contenu).hexdigest() != empreintes.get(nom):
                raise ValueError(f"empreinte différente : {nom}")
            archive.writestr(nom, contenu)
    return sortie.getvalue()


def setup_shumaint_relais_maj_routes(*, api: APIRouter) -> None:
    envois: Dict[str, Deque[Tuple[float, int]]] = defaultdict(deque)   # adresse IP → (instant, octets)

    async def _relayer(chemin: str, request: Request, type_mime: str) -> Response:
        ip = request.client.host if request.client else "inconnue"
        file = envois[ip]
        while file and time.monotonic() - file[0][0] > 3600:
            file.popleft()
        if sum(o for _, o in file) > OCTETS_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop de téléchargements depuis cette adresse : réessayez dans une heure.")
        try:
            async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "SAWALI-relais-ShuMaint"}) as client:
                amont = await client.get(f"{RACINE}/{chemin}")
        except Exception:
            raise HTTPException(status_code=502, detail="GitHub ne répond pas au serveur : réessayez plus tard.")
        if amont.status_code != 200 or len(amont.content) > TAILLE_MAX:
            raise HTTPException(status_code=404 if amont.status_code == 404 else 502, detail="Fichier indisponible")
        file.append((time.monotonic(), len(amont.content)))
        return Response(content=amont.content, media_type=type_mime)

    @api.get("/shumaint-maj/ShuMaint.zip")
    async def archive(request: Request):
        """Lot 752 — téléchargement de la dernière version pour une première installation (les trois fichiers en un)."""
        fiche_txt = (await _relayer("version.txt", request, "text/plain")).body.decode("utf-8", "replace")
        version, empreintes = lire_fiche(fiche_txt)
        if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version) or len(empreintes) != len(FICHIERS_PERMIS):
            raise HTTPException(status_code=502, detail="Fiche de version illisible")
        reponses = await asyncio.gather(*(_relayer(f"versions/{version}/{nom}", request, "application/octet-stream") for nom in FICHIERS_PERMIS))
        try:
            contenu = await asyncio.to_thread(fabriquer_zip, {nom: r.body for nom, r in zip(FICHIERS_PERMIS, reponses)}, empreintes)
        except ValueError:
            raise HTTPException(status_code=502, detail="Fichiers publiés incohérents : réessayez plus tard.")
        return Response(content=contenu, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="ShuMaint-{version}.zip"'})

    @api.get("/shumaint-maj/version.txt")
    async def fiche(request: Request):
        return await _relayer("version.txt", request, "text/plain; charset=utf-8")

    @api.get("/shumaint-maj/versions/{version}/{nom}")
    async def fichier(version: str, nom: str, request: Request):
        if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version) or nom not in FICHIERS_PERMIS:
            raise HTTPException(status_code=404, detail="Fichier inconnu")
        return await _relayer(f"versions/{version}/{nom}", request, "application/octet-stream")
