# routes/pastille_liluvine.py — Lot 663 : la PASTILLE DE LILUVINE servie par SAWALI. Règles pures : backend/pastille_liluvine.py.
#
#   GET  /liluvine/pastille.png?taille=48|96|192|512   PUBLIQUE : l'image fusionnée (logo SAWALI + avatar de Liluvine), pour toute application
#   GET  /admin/liluvine-pastille                      état de l'avatar (administrateur et superviseur)
#   POST /admin/liluvine-pastille/actualiser           relit l'avatar réglé dans « Personnalisation visuelle » et refait la pastille
#
# L'avatar est celui de Paramètres → « Liluvine PRO — Personnalisation visuelle » (settings.liluvine_pro_avatar_url).
# Constat du 29/12/2026 : le fichier de l'avatar avait disparu du serveur. Désormais une COPIE de l'avatar (PNG réduit) est gardée
# en base (collection `liluvine_pastille`) : la pastille ne dépend plus du fichier d'origine.
# Règle 7 : la route publique ne lit que la base et la mémoire ; la relecture du fichier (stockage R2) se fait en ARRIÈRE-PLAN.
from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from fastapi import Depends, HTTPException, Response

import pastille_liluvine as pl

LOGO = Path(__file__).resolve().parent.parent / "pastille" / "logo_sawali.png"
ROLES = ("admin", "super_admin", "superviseur")
MEMOIRE_S = 60                                   # la fiche lue en base est gardée une minute


def setup_pastille_liluvine_routes(*, db, api, get_current_user, lire_fichier: Optional[Callable] = None) -> None:
    memoire: Dict[str, Any] = {"fiche": None, "lu_s": 0.0, "images": {}, "tache": None}
    logo = LOGO.read_bytes()

    async def _lire_fichier(identifiant: str) -> Optional[bytes]:
        """Octets d'un fichier de SAWALI (collection `files`) : sur le disque, sinon rapatrié du stockage. None s'il est introuvable."""
        from chemins import UPLOAD_DIR
        from fichiers_absents import rapatrier_fichier
        meta = await db.files.find_one({"id": identifiant}, {"_id": 0})
        if not meta or not meta.get("stored_name"):
            return None
        chemin = Path(UPLOAD_DIR) / meta["stored_name"]
        if not chemin.exists() and not await rapatrier_fichier(db, meta, chemin):
            return None
        return await asyncio.to_thread(chemin.read_bytes)

    lecteur = lire_fichier or _lire_fichier

    async def _adresse_reglee() -> str:
        s = await db.settings.find_one({"_id": "global"}, {"_id": 0, "liluvine_pro_avatar_url": 1}) or {}
        return str(s.get("liluvine_pro_avatar_url") or "").strip()

    async def _relire(adresse: str) -> Dict[str, Any]:
        """Relit l'avatar réglé et range sa copie en base. Un avatar introuvable ne fait JAMAIS perdre la copie déjà gardée de la MÊME adresse."""
        ancienne = await db.liluvine_pastille.find_one({"id": "avatar"}, {"_id": 0}) or {}
        etat, image = "aucun", None
        if adresse:
            identifiant = pl.identifiant_fichier(adresse)
            if not identifiant:
                etat = "externe"
            else:
                try:
                    octets = await lecteur(identifiant)
                except Exception:  # noqa: BLE001 — panne du stockage : rien n'est prouvé, on garde ce que l'on a
                    octets = None
                if octets is None:
                    etat = "absent"
                else:
                    image = await asyncio.to_thread(pl.lire_avatar, octets)
                    etat = "valide" if image else "invalide"
        if etat == "absent" and ancienne.get("adresse") == adresse and ancienne.get("image"):
            etat, image = "valide", bytes(ancienne["image"])           # la copie gardée sert toujours
        fiche = {"id": "avatar", "adresse": adresse, "etat": etat, "image": image,
                 "version": hashlib.sha256((image or b"") + etat.encode()).hexdigest()[:12], "lu_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")}
        await db.liluvine_pastille.update_one({"id": "avatar"}, {"$set": fiche}, upsert=True)
        memoire.update({"fiche": fiche, "lu_s": time.time(), "images": {}})
        return fiche

    async def _fiche() -> Dict[str, Any]:
        """La fiche de l'avatar, gardée une minute. Si l'adresse réglée a changé (ou n'a jamais été lue), la relecture part en arrière-plan
        et la pastille connue (au pire le logo seul) est servie tout de suite."""
        maintenant = time.time()
        if memoire["fiche"] is not None and maintenant - memoire["lu_s"] < MEMOIRE_S:
            return memoire["fiche"]
        fiche, adresse = await asyncio.gather(db.liluvine_pastille.find_one({"id": "avatar"}, {"_id": 0}), _adresse_reglee())
        fiche = fiche or {"id": "avatar", "adresse": None, "etat": "aucun", "image": None, "version": "logo"}
        if fiche.get("image") is not None:
            fiche["image"] = bytes(fiche["image"])
        if fiche.get("adresse") != adresse and (memoire["tache"] is None or memoire["tache"].done()):
            memoire["tache"] = asyncio.create_task(_relire(adresse))
        if memoire["fiche"] is None or memoire["fiche"].get("version") != fiche.get("version"):
            memoire["images"] = {}
        memoire.update({"fiche": fiche, "lu_s": maintenant})
        return fiche

    def _autoriser(user: dict) -> None:
        if user.get("role") not in ROLES:
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur et au superviseur")

    def _public(fiche: Dict[str, Any]) -> Dict[str, Any]:
        etat = fiche.get("etat") or "aucun"
        return {"etat": etat, "message": pl.ETATS.get(etat, ""), "avatar_utilise": etat == "valide", "version": fiche.get("version") or "logo",
                "lu_le": fiche.get("lu_le") or "", "tailles": list(pl.TAILLES), "adresse": "/api/liluvine/pastille.png"}

    @api.get("/liluvine/pastille.png", tags=["Liluvine — pastille"])
    async def pastille(taille: int = pl.TAILLE_DEFAUT):
        """Image publique (aucune donnée personnelle : un logo et un avatar d'assistant). Gardée 10 minutes par les navigateurs."""
        fiche = await _fiche()
        cote = pl.taille_permise(taille)
        if cote not in memoire["images"]:
            memoire["images"][cote] = await asyncio.to_thread(pl.fusionner, logo, fiche.get("image") if fiche.get("etat") == "valide" else None, cote)
        return Response(content=memoire["images"][cote], media_type="image/png",
                        headers={"Cache-Control": "public, max-age=600", "ETag": f'"{fiche.get("version") or "logo"}-{cote}"', "X-Content-Type-Options": "nosniff"})

    @api.get("/admin/liluvine-pastille", tags=["Liluvine — pastille"])
    async def etat(user: dict = Depends(get_current_user)):
        _autoriser(user)
        return _public(await _fiche())

    @api.post("/admin/liluvine-pastille/actualiser", tags=["Liluvine — pastille"])
    async def actualiser(user: dict = Depends(get_current_user)):
        """Relit tout de suite l'avatar réglé (après un nouvel avatar, ou pour vérifier)."""
        _autoriser(user)
        return _public(await _relire(await _adresse_reglee()))
