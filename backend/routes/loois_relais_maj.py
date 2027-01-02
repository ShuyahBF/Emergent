"""Lot 675 — relais des mises à jour de Loois quand GitHub ne répond pas chez un client.

Constat (PHL, 30/12/2026) : la connexion du serveur vers api.github.com échoue en journée alors que SAWALI reste joignable.
Loois interroge donc SAWALI à la place : SAWALI lit les publications du dépôt PUBLIC « ShuyahBF/Loois-MAJ » et relaie les archives.

Sécurité : aucune adresse ne vient de l'appelant (seuls une version et un nom de fichier CONNUS sont acceptés), les fichiers sont déjà
publics, et le volume envoyé à une même adresse IP est plafonné.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

logger = logging.getLogger("loois_relais_maj")

URL_PUBLICATIONS = "https://api.github.com/repos/ShuyahBF/Loois-MAJ/releases?per_page=15"
PREFIXE_FICHIERS = "https://github.com/ShuyahBF/Loois-MAJ/releases/download/"
FICHIERS_PERMIS = ("Loois.zip", "LooisSyncService.zip")
ADRESSE_PUBLIQUE = "https://api.sawalismartsystems.com/api/loois-maj"
# Lot 717 : composant .NET 8 (bureau) demandé par SAWALI Assistance — adresse FIXE chez Microsoft, jamais reçue de l'appelant
URL_DOTNET = "https://aka.ms/dotnet/8.0/windowsdesktop-runtime-win-x64.exe"
URL_VC_REDIST = "https://aka.ms/vs/16/release/vc_redist.x64.exe"     # lot 723 : version indiquée par Microsoft pour .NET sur ces serveurs
DUREE_CACHE = 300                       # la liste des publications est relue au plus toutes les 5 minutes
OCTETS_PAR_HEURE = 700 * 1024 * 1024    # par adresse IP : de quoi faire plusieurs mises à jour complètes, pas plus


def publications_utiles(brutes: Any) -> List[Dict[str, Any]]:
    """Ne garde que les publications finales et les deux archives de Loois (format de GitHub, lu tel quel par Loois)."""
    sortie: List[Dict[str, Any]] = []
    for p in brutes if isinstance(brutes, list) else []:
        if not isinstance(p, dict) or p.get("draft") or p.get("prerelease"):
            continue
        version = str(p.get("tag_name") or "")
        if not version or not all(c.isdigit() or c == "." for c in version):
            continue
        fichiers = [{"name": a.get("name"), "size": int(a.get("size") or 0), "source": a.get("browser_download_url")}
                    for a in p.get("assets") or []
                    if isinstance(a, dict) and a.get("name") in FICHIERS_PERMIS
                    and str(a.get("browser_download_url") or "").startswith(PREFIXE_FICHIERS)]
        if fichiers:
            sortie.append({"tag_name": version, "draft": False, "prerelease": False, "assets": fichiers})
    return sortie


def liste_pour_loois(publications: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Même liste, mais les adresses de téléchargement pointent sur SAWALI."""
    return [{**p, "assets": [{"name": a["name"], "size": a["size"],
                              "browser_download_url": f"{ADRESSE_PUBLIQUE}/fichier/{p['tag_name']}/{a['name']}"}
                             for a in p["assets"]]}
            for p in publications]


def trouver_fichier(publications: List[Dict[str, Any]], version: str, nom: str) -> Optional[str]:
    """Adresse GitHub d'un fichier publié, ou None (jamais une adresse fabriquée avec ce que l'appelant envoie)."""
    for p in publications:
        if p["tag_name"] == version:
            for a in p["assets"]:
                if a["name"] == nom:
                    return a["source"]
    return None


_cache: Dict[str, Any] = {"lu_a": 0.0, "publications": []}   # dernière liste lue (partagée avec le tableau des postes)
_taches: set = set()


async def _lire_publications() -> List[Dict[str, Any]]:
    if _cache["publications"] and time.monotonic() - _cache["lu_a"] < DUREE_CACHE:
        return _cache["publications"]
    try:
        async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "SAWALI-relais-Loois"}) as client:
            reponse = await client.get(URL_PUBLICATIONS)
            reponse.raise_for_status()
            lues = publications_utiles(reponse.json())
        if lues:
            _cache.update(lu_a=time.monotonic(), publications=lues)
    except Exception as exc:  # GitHub indisponible : on sert la dernière liste connue
        logger.warning("Relais Loois : liste des publications illisible (%s)", type(exc).__name__)
    return _cache["publications"]


def plus_recente(publications: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return max(publications, key=lambda p: tuple(int(x) for x in p["tag_name"].split(".") if x), default=None)


def derniere_version_connue() -> Optional[str]:
    """Version en cours de Loois SANS attendre GitHub : valeur en mémoire, relecture en arrière-plan si elle est ancienne."""
    if not _cache["publications"] or time.monotonic() - _cache["lu_a"] >= DUREE_CACHE:
        tache = asyncio.create_task(_lire_publications())
        _taches.add(tache)
        tache.add_done_callback(_taches.discard)
    derniere = plus_recente(_cache["publications"])
    return derniere["tag_name"] if derniere else None


def setup_loois_relais_maj_routes(*, api: APIRouter, get_current_user) -> None:
    envois: Dict[str, Deque[Tuple[float, int]]] = defaultdict(deque)   # adresse IP → (instant, octets)
    compteurs = {"listes": 0, "fichiers": 0, "octets": 0}              # depuis le dernier redémarrage du serveur

    async def _publications() -> List[Dict[str, Any]]:
        lues = await _lire_publications()
        if not lues:
            raise HTTPException(status_code=503, detail="Publications de Loois momentanément illisibles : réessayez plus tard.")
        return lues

    def _reserver(ip: str, octets: int) -> None:
        maintenant = time.monotonic()
        file = envois[ip]
        while file and maintenant - file[0][0] > 3600:
            file.popleft()
        if sum(o for _, o in file) + octets > OCTETS_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop de téléchargements depuis cette adresse : réessayez dans une heure.")
        file.append((maintenant, octets))

    @api.get("/loois-maj/releases")
    async def liste():
        compteurs["listes"] += 1
        return liste_pour_loois(await _publications())

    @api.get("/loois-maj/fichier/{version}/{nom}")
    async def fichier(version: str, nom: str, request: Request):
        source = trouver_fichier(await _publications(), version, nom)
        if not source:
            raise HTTPException(status_code=404, detail="Fichier inconnu")
        entetes = {"User-Agent": "SAWALI-relais-Loois", "Accept-Encoding": "identity"}
        plage = request.headers.get("range", "")
        if plage.startswith("bytes=") and "," not in plage:   # une seule plage : reprise et mise à jour différentielle
            entetes["Range"] = plage
        client = httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True)
        try:
            amont = await client.send(client.build_request("GET", source, headers=entetes), stream=True)
        except Exception:
            await client.aclose()
            raise HTTPException(status_code=502, detail="GitHub ne répond pas au serveur : réessayez plus tard.")
        try:
            if amont.status_code not in (200, 206):
                raise HTTPException(status_code=416 if amont.status_code == 416 else 502, detail="Fichier indisponible chez GitHub")
            taille = int(amont.headers.get("content-length") or 0)
            _reserver(request.client.host if request.client else "inconnue", taille)
        except BaseException:
            await amont.aclose()
            await client.aclose()
            raise
        compteurs["fichiers"] += 1
        compteurs["octets"] += taille

        async def _flux():
            try:
                async for morceau in amont.aiter_raw(65536):
                    yield morceau
            finally:
                await amont.aclose()
                await client.aclose()

        retour = {k: amont.headers[k] for k in ("content-length", "content-range") if k in amont.headers}
        retour["Accept-Ranges"] = "bytes"
        return StreamingResponse(_flux(), status_code=amont.status_code, headers=retour, media_type="application/zip")

    @api.get("/loois-maj/dotnet-bureau")
    async def dotnet_bureau(request: Request):
        """Lot 717 — relais quand un poste ne joint pas aka.ms. Le service Loois vérifie la signature Microsoft avant tout lancement."""
        return await _relais_microsoft(request, URL_DOTNET)

    @api.get("/loois-maj/vc-redist")
    async def vc_redist(request: Request):
        """Lot 723 — composant Visual C++ x64 exigé par .NET 8 sur Windows Server 2012 / 2012 R2 (adresse Microsoft FIXE)."""
        return await _relais_microsoft(request, URL_VC_REDIST)

    async def _relais_microsoft(request: Request, adresse: str):
        client = httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True)
        entetes = {"User-Agent": "SAWALI-relais-Loois", "Accept-Encoding": "identity"}
        plage = request.headers.get("range", "")
        if plage.startswith("bytes=") and "," not in plage:
            entetes["Range"] = plage
        try:
            amont = await client.send(client.build_request("GET", adresse, headers=entetes), stream=True)
        except Exception:
            await client.aclose()
            raise HTTPException(status_code=502, detail="Microsoft ne répond pas au serveur : réessayez plus tard.")
        try:
            if amont.status_code not in (200, 206):
                raise HTTPException(status_code=502, detail="Composant indisponible chez Microsoft")
            taille = int(amont.headers.get("content-length") or 0)
            _reserver(request.client.host if request.client else "inconnue", taille)
        except BaseException:
            await amont.aclose()
            await client.aclose()
            raise

        async def _flux():
            try:
                async for morceau in amont.aiter_raw(65536):
                    yield morceau
            finally:
                await amont.aclose()
                await client.aclose()

        retour = {k: amont.headers[k] for k in ("content-length", "content-range") if k in amont.headers}
        return StreamingResponse(_flux(), status_code=amont.status_code, headers=retour, media_type="application/octet-stream")

    @api.get("/admin/loois-maj/etat")
    async def etat(user: Dict[str, Any] = Depends(get_current_user)):
        if (user or {}).get("role") not in ("admin", "superviseur"):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        publications = await _publications()
        derniere = plus_recente(publications)
        return {"derniere_version": derniere["tag_name"],
                "fichiers": [{"nom": a["name"], "taille": a["size"]} for a in derniere["assets"]],
                "depuis_redemarrage": compteurs}
