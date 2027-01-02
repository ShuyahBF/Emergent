"""Lot 719 — MUR D'ÉCRANS de la télé (webOS) : jusqu'à 4 appareils regardés en même temps, sans rien commander.

  GET  /assistance-mur/tv                      la page de la télé (HTML, JavaScript simple pour les télés anciennes)
  POST /assistance-mur/nouveau                 la télé s'annonce : identifiant secret (une fois) + code à 6 chiffres (15 min)
  GET  /assistance-mur/etat                    code tant qu'elle n'est pas reliée, puis la liste des appareils
  POST /assistance-mur/sessions                regarder un appareil (mode « voir » imposé ; la personne doit accepter comme d'habitude)
  GET/POST /assistance-mur/sessions/{sid}[/arreter]
  POST/GET/DELETE /controle-distance/teles     le super-administrateur relie une télé au support
  POST/GET/DELETE /cad/pilote/teles            le titulaire d'un abonnement relie une télé à SES appareils
"""
from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

PAGE = Path(__file__).resolve().parent.parent / "assistance_mur_tv.html"
CODE_MINUTES = 15
LIAISON_JOURS = 30
EN_TETE = "x-tele"


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    nom: str = Field(default="Télé", max_length=60)


class Regarder(BaseModel):
    poste_id: str = Field(min_length=1, max_length=120)


def _h(v: str) -> str:
    return hashlib.sha256(v.encode("utf-8")).hexdigest()


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def setup_assistance_mur(*, db, router: APIRouter, demander: Callable, etat: Callable, arreter: Callable,
                         technicien: Callable, pilote: Callable, appareil_du_compte: Callable, est_super_admin: Callable,
                         modele_demande: type) -> None:
    essais: Dict[str, List[float]] = {}

    def limiter(cle: str, maximum: int) -> None:
        t = time.monotonic()
        recents = [x for x in essais.get(cle, []) if t - x < 3600]
        if len(recents) >= maximum:
            raise HTTPException(status_code=429, detail="Trop d'essais : réessayez dans une heure.")
        if len(essais) > 5000:
            essais.clear()
        essais[cle] = recents + [t]

    async def tele(request: Request) -> Dict[str, Any]:
        secret = request.headers.get(EN_TETE) or ""
        t = await db.assistance_teles.find_one({"secret_h": _h(secret)}, {"_id": 0}) if secret else None
        if not t or _maintenant().isoformat() > t.get("expire_le", ""):
            raise HTTPException(status_code=401, detail="Télé non reliée ou liaison expirée.")
        return t

    async def qui(t: Dict[str, Any]) -> Dict[str, Any]:
        """La personne au nom de qui la télé regarde, revérifiée à chaque fois."""
        p = t.get("proprietaire") or {}
        if p.get("type") == "support":
            u = await db.users.find_one({"id": p.get("user_id")}, {"_id": 0, "password_hash": 0})
            if not u or not est_super_admin(u):
                raise HTTPException(status_code=401, detail="Le compte qui a relié cette télé n'a plus ce droit.")
            return u
        compte = await db.cad_comptes.find_one({"id": p.get("compte_id")}, {"_id": 0})
        import cad as R
        if R.etat_compte(compte, _maintenant().date()) != "actif":
            raise HTTPException(status_code=401, detail="Abonnement inactif.")
        return {"id": f"cad:{compte['id']}", "full_name": f"{t.get('nom')} ({compte.get('nom')})", "email": "", "role": "abonne",
                "compte": compte}

    @router.get("/assistance-mur/tv", response_class=HTMLResponse, include_in_schema=False)
    async def page():
        return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})

    @router.post("/assistance-mur/nouveau")
    async def nouveau(request: Request):
        limiter(f"ip:{(request.headers.get('x-forwarded-for') or '').split(',')[-1].strip()}", 30)
        secret, code = secrets.token_urlsafe(32), f"{secrets.randbelow(1_000_000):06d}"
        maintenant = _maintenant()
        await db.assistance_teles.delete_many({"proprietaire": None, "code_expire": {"$lt": maintenant.isoformat()}})
        await db.assistance_teles.insert_one({
            "id": uuid.uuid4().hex[:12], "secret_h": _h(secret), "code": code, "proprietaire": None, "nom": "",
            "code_expire": (maintenant + timedelta(minutes=CODE_MINUTES)).isoformat(),
            "expire_le": (maintenant + timedelta(minutes=CODE_MINUTES)).isoformat(), "cree_le": maintenant.isoformat()})
        return {"secret": secret, "code": code}

    @router.get("/assistance-mur/etat")
    async def etat_tele(request: Request):
        t = await tele(request)
        if not t.get("proprietaire"):
            return {"relie": False, "code": t.get("code")}
        user = await qui(t)
        # Liaison retenue : tant que la télé sert, son échéance repart pour LIAISON_JOURS (au plus une écriture par jour)
        echeance = _maintenant() + timedelta(days=LIAISON_JOURS)
        if t.get("expire_le", "") < (echeance - timedelta(days=1)).isoformat():
            await db.assistance_teles.update_one({"id": t["id"]}, {"$set": {"expire_le": echeance.isoformat()}})
        filtre = ({"cle_client_code": f"CAD-{user['compte']['id']}"} if user.get("role") == "abonne"
                  else {"cle_client_code": {"$nin": [None, ""]}})
        fiches = await db.support_loois_postes.find(
            filtre, {"_id": 0, "id": 1, "nom": 1, "signal_controle_distance": 1}).sort("signal_controle_distance", -1).limit(500).to_list(500)
        limite = (_maintenant() - timedelta(minutes=2)).isoformat()
        liste = [{"poste_id": f["id"], "nom": f.get("nom"), "en_ligne": str(f.get("signal_controle_distance") or "") >= limite} for f in fiches]
        liste.sort(key=lambda x: (not x["en_ligne"], (x["nom"] or "").lower()))
        return {"relie": True, "nom": t.get("nom"), "code": t.get("code") or "", "appareils": liste}

    @router.post("/assistance-mur/sessions")
    async def regarder(d: Regarder, request: Request):
        t = await tele(request)
        user = await qui(t)
        if user.get("role") == "abonne":
            await appareil_du_compte(d.poste_id, user)
        r = await demander(modele_demande(poste_id=d.poste_id, mode="voir"), user)
        if not r.get("observateur"):       # la télé ne filme rien : pas de vidéo, ni de ticket pour un abonné
            maj: Dict[str, Any] = {"sans_video": True, "depuis_tele": True}
            if user.get("role") == "abonne":
                maj.update(client_id=None, client_nom=None, par_abonne=True)
            await db.controle_distance_sessions.update_one({"id": r["session_id"]}, {"$set": maj})
        return r

    @router.get("/assistance-mur/sessions/{sid}")
    async def suivre(sid: str, request: Request):
        return await etat(sid, await qui(await tele(request)))

    @router.post("/assistance-mur/sessions/{sid}/arreter")
    async def stopper(sid: str, request: Request):
        return await arreter(sid, await qui(await tele(request)))

    # ---- liaison d'une télé à un compte ---------------------------------------------------------------------------
    async def relier(d: Code, proprietaire: Dict[str, Any], cle: str) -> dict:
        limiter(f"code:{cle}", 10)
        maintenant = _maintenant()
        r = await db.assistance_teles.update_one(
            {"code": d.code, "proprietaire": None, "code_expire": {"$gte": maintenant.isoformat()}},
            {"$set": {"proprietaire": proprietaire, "nom": d.nom.strip() or "Télé", "relie_le": maintenant.isoformat(),
                      "expire_le": (maintenant + timedelta(days=LIAISON_JOURS)).isoformat()}})
        if not r.modified_count:
            raise HTTPException(status_code=404, detail="Code inconnu ou périmé : relisez le code affiché sur la télé.")
        return {"ok": True}

    async def lister(filtre: Dict[str, Any]) -> dict:
        lignes = await db.assistance_teles.find(filtre, {"_id": 0, "id": 1, "nom": 1, "code": 1, "relie_le": 1, "expire_le": 1}).to_list(50)
        return {"teles": [x for x in lignes if x.get("expire_le", "") > _maintenant().isoformat()]}

    def super_seul(user: Dict[str, Any]) -> None:
        if not est_super_admin(user):
            raise HTTPException(status_code=403, detail="Réservé au super-administrateur")

    def titulaire(p: Dict[str, Any]) -> str:
        if not p["compte"].get("_titulaire", True):
            raise HTTPException(status_code=403, detail="Réservé au titulaire de l'abonnement.")
        return p["compte"]["id"]

    @router.post("/controle-distance/teles")
    async def relier_support(d: Code, user: Dict[str, Any] = Depends(technicien)):
        super_seul(user)
        return await relier(d, {"type": "support", "user_id": user.get("id")}, str(user.get("id")))

    @router.get("/controle-distance/teles")
    async def teles_support(user: Dict[str, Any] = Depends(technicien)):
        super_seul(user)
        return await lister({"proprietaire.type": "support"})

    @router.delete("/controle-distance/teles/{tele_id}")
    async def retirer_support(tele_id: str, user: Dict[str, Any] = Depends(technicien)):
        super_seul(user)
        await db.assistance_teles.delete_one({"id": tele_id, "proprietaire.type": "support"})
        return {"ok": True}

    @router.post("/cad/pilote/teles")
    async def relier_abonne(d: Code, p: Dict[str, Any] = Depends(pilote)):
        compte_id = titulaire(p)
        return await relier(d, {"type": "abonne", "compte_id": compte_id}, compte_id)

    @router.get("/cad/pilote/teles")
    async def teles_abonne(p: Dict[str, Any] = Depends(pilote)):
        return await lister({"proprietaire.compte_id": titulaire(p)})

    @router.delete("/cad/pilote/teles/{tele_id}")
    async def retirer_abonne(tele_id: str, p: Dict[str, Any] = Depends(pilote)):
        await db.assistance_teles.delete_one({"id": tele_id, "proprietaire.compte_id": titulaire(p)})
        return {"ok": True}
