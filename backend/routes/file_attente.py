# routes/file_attente.py — Lot 662 : routes de l'ÉCRAN DE FILE D'ATTENTE. Règles pures : backend/file_attente.py.
#
# Télé (sans compte ; la télé prouve qui elle est par son secret, gardé chez elle) :
#   GET  /file-attente/tv                 la page de la télé (HTML)
#   POST /file-attente/tv/nouveau         une télé s'annonce : reçoit son identifiant, son secret (une fois) et un code à 6 chiffres
#   GET  /file-attente/tv/{id}/etat       code à afficher tant qu'elle n'est pas reliée ; ensuite réglages, tickets appelés, numéros en attente
# Administrateur (Paramètres → « 📺 Écrans De File D'Attente ») :
#   GET    /admin/file-attente/ecrans             les écrans reliés
#   POST   /admin/file-attente/ecrans/relier      relier la télé qui affiche ce code
#   PUT    /admin/file-attente/ecrans/{id}        régler un écran
#   DELETE /admin/file-attente/ecrans/{id}        retirer un écran (la télé réaffiche un code)
# Tickets (administrateur et superviseur, écran « Consignes à Liluvine » → Tickets d'attente) :
#   POST /admin/file-attente/tickets              créer un ticket au guichet (personne venue sur place)
#   POST /admin/liluvine-tickets/{id}/appeler     appeler un ticket à un guichet (ou annuler l'appel)
from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

import file_attente as fa
import tickets_attente as ta

ROLES_ADMIN = ("admin", "super_admin")
ROLES_TICKETS = ("admin", "super_admin", "superviseur")
PAGE = Path(__file__).resolve().parent.parent / "file_attente_tv.html"


# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction)
class Liaison(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    nom: str = Field(default="", max_length=60)


class Reglages(BaseModel):
    nom: str = Field(default="", max_length=60)
    client_id: str = Field(default="", max_length=80)
    source: str = "aucune"
    adresse: str = Field(default="", max_length=500)
    son: bool = False
    duree_liste: int = fa.DUREE_LISTE
    duree_actualites: int = fa.DUREE_ACTUALITES
    message: str = Field(default="", max_length=200)
    actif: bool = True


class Appel(BaseModel):
    guichet: str = Field(default="", max_length=fa.GUICHET_MAX)
    appele: bool = True                      # False = annuler l'appel (le ticket retourne en attente)


class TicketGuichet(BaseModel):
    client_id: str = Field(default="", max_length=80)


def texte_page() -> str:
    return PAGE.read_text(encoding="utf-8")


def empreinte_page() -> str:
    """Empreinte de la page servie : la télé se recharge seule quand elle change (même principe que la télé de Pollen-i)."""
    return hashlib.sha256(texte_page().encode("utf-8")).hexdigest()[:12]


def setup_file_attente_routes(*, db, api, get_current_user) -> None:
    essais: Dict[str, List[float]] = {}      # limites par adresse IP (mémoire du serveur)
    pret = {"index": False}

    def _ip(request: Request) -> str:
        return (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "")

    def _admin(user: dict) -> None:
        if user.get("role") not in ROLES_ADMIN:
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")

    def _tickets(user: dict) -> None:
        if user.get("role") not in ROLES_TICKETS and user.get("tracked_role") not in ("Administrateur", "Superviseur"):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur et au superviseur")

    def _par(user: dict) -> str:
        return user.get("full_name") or user.get("email") or ""

    async def _index() -> None:
        """Index des filtres de la télé (règle 7), posés une fois."""
        if pret["index"]:
            return
        await asyncio.gather(db.file_attente_ecrans.create_index("id", unique=True), db.file_attente_ecrans.create_index("code"),
                             db.tickets_attente.create_index([("client_id", 1), ("donne_le", -1)]))
        pret["index"] = True

    # ------------------------------------------------------------------ télé
    @api.get("/file-attente/tv", response_class=HTMLResponse, tags=["File d'attente"], include_in_schema=False)
    async def page_tele():
        return HTMLResponse(texte_page().replace("__EMPREINTE_PAGE__", empreinte_page()), headers={"Cache-Control": "no-store"})

    @api.post("/file-attente/tv/nouveau", tags=["File d'attente"])
    async def tele_nouvelle(request: Request):
        """Une télé s'annonce. 20 annonces par heure et par adresse IP ; les télés jamais reliées sont oubliées après une heure."""
        await _index()
        maintenant = time.time()
        journal = essais.setdefault("tv:" + _ip(request), [])
        if fa.limite_atteinte(journal, maintenant, 20, 3600):
            raise HTTPException(status_code=429, detail="Trop de télés annoncées depuis cette connexion. Réessayez dans une heure.")
        journal.append(maintenant)
        await db.file_attente_ecrans.delete_many({"relie": False, "cree_s": {"$lt": maintenant - fa.CODE_VALIDITE_S}})
        secret = secrets.token_urlsafe(32)
        # code unique parmi les télés en attente (quelques tirages suffisent)
        for _ in range(8):
            code = fa.nouveau_code()
            if not await db.file_attente_ecrans.find_one({"code": code, "relie": False}, {"_id": 0, "id": 1}):
                break
        fiche = {"id": secrets.token_hex(12), "secret": fa.empreinte(secret), "code": code, "relie": False, "cree_s": maintenant, "vu_s": maintenant}
        await db.file_attente_ecrans.insert_one(dict(fiche))
        return {"id": fiche["id"], "secret": secret, "code": code}

    @api.get("/file-attente/tv/{identifiant}/etat", tags=["File d'attente"])
    async def tele_etat(identifiant: str, x_tele_secret: Optional[str] = Header(default="")):
        """État lu par la télé toutes les 3 secondes. Secret faux ou télé retirée : 404 (la télé s'annonce de nouveau)."""
        await _index()
        ecran = await db.file_attente_ecrans.find_one({"id": identifiant}, {"_id": 0})
        if not ecran or not x_tele_secret or not secrets.compare_digest(ecran.get("secret") or "", fa.empreinte(x_tele_secret)):
            raise HTTPException(status_code=404, detail="Télé inconnue")
        maintenant = time.time()
        if not ecran.get("relie"):
            if maintenant - float(ecran.get("cree_s") or 0) > fa.CODE_VALIDITE_S:
                await db.file_attente_ecrans.delete_one({"id": identifiant})
                raise HTTPException(status_code=404, detail="Code expiré")
            return {"relie": False, "code": ecran.get("code"), "page": empreinte_page()}
        jour = datetime.utcnow().strftime("%Y-%m-%dT00:00:00")
        # les deux opérations sont indépendantes : lancées ensemble (règle de parallélisation)
        tickets, _ = await asyncio.gather(
            db.tickets_attente.find({"client_id": ecran.get("client_id") or "", "donne_le": {"$gte": jour}, "rappele": {"$ne": True}},
                                    {"_id": 0, "numero": 1, "donne_le": 1, "appele_le": 1, "guichet": 1, "rappele": 1}).to_list(500),
            db.file_attente_ecrans.update_one({"id": identifiant}, {"$set": {"vu_s": maintenant}}))
        return {"relie": True, "actif": ecran.get("actif") is not False, "reglages": fa.reglages_tele(ecran), **fa.vue_tele(tickets),
                "heure": datetime.utcnow().strftime("%H:%M"), "page": empreinte_page()}

    # ------------------------------------------------------------------ administrateur : écrans
    @api.get("/admin/file-attente/ecrans", tags=["File d'attente"])
    async def ecrans(user: dict = Depends(get_current_user)):
        _admin(user)
        await _index()
        # écrans et clients : deux lectures indépendantes, lancées ensemble
        liste, comptes = await asyncio.gather(
            db.file_attente_ecrans.find({"relie": True}, {"_id": 0, "secret": 0, "code": 0}).sort("relie_le", 1).to_list(fa.ECRANS_MAX),
            db.users.find({"role": "client"}, {"_id": 0, "id": 1, "company": 1, "full_name": 1}).to_list(2000))
        clients = sorted(({"id": c.get("id"), "nom": c.get("company") or c.get("full_name") or c.get("id")} for c in comptes if c.get("id")),
                         key=lambda c: str(c["nom"]).lower())
        maintenant = time.time()
        return {"ecrans": [fa.fiche_admin(e, maintenant) for e in liste], "clients": clients, "sources": fa.SOURCES, "maximum": fa.ECRANS_MAX,
                "durees": {"min": fa.DUREE_MIN, "max": fa.DUREE_MAX}, "adresse_tele": "/api/file-attente/tv"}

    @api.post("/admin/file-attente/ecrans/relier", tags=["File d'attente"])
    async def relier(payload: Liaison, user: dict = Depends(get_current_user)):
        """Relie la télé qui affiche ce code. 10 codes faux en 15 minutes par administrateur : 429."""
        _admin(user)
        await _index()
        maintenant = time.time()
        journal = essais.setdefault("code:" + str(user.get("id") or ""), [])
        if fa.limite_atteinte(journal, maintenant, 10, 900):
            raise HTTPException(status_code=429, detail="Trop de codes faux. Réessayez dans 15 minutes.")
        if await db.file_attente_ecrans.count_documents({"relie": True}) >= fa.ECRANS_MAX:
            raise HTTPException(status_code=409, detail=f"{fa.ECRANS_MAX} écrans au plus : retirez-en un d'abord.")
        code = fa.code_propre(payload.code)
        tele = await db.file_attente_ecrans.find_one({"code": code, "relie": False, "cree_s": {"$gte": maintenant - fa.CODE_VALIDITE_S}}, {"_id": 0, "id": 1})
        if len(code) != 6 or not tele:
            journal.append(maintenant)
            raise HTTPException(status_code=404, detail="Aucune télé n'affiche ce code. Vérifiez le code à l'écran (il change au bout d'une heure).")
        try:
            reglages = fa.nettoyer_reglages({"nom": payload.nom or "Salle d'attente"})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        await db.file_attente_ecrans.update_one({"id": tele["id"]}, {"$set": {**reglages, "relie": True, "code": "", "relie_par": _par(user),
                                                                                "relie_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")}})
        return {"ok": True, "id": tele["id"], "nom": reglages["nom"]}

    @api.put("/admin/file-attente/ecrans/{identifiant}", tags=["File d'attente"])
    async def regler(identifiant: str, payload: Reglages, user: dict = Depends(get_current_user)):
        _admin(user)
        try:
            reglages = fa.nettoyer_reglages(payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if reglages["client_id"] and not await db.users.find_one({"id": reglages["client_id"]}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Client introuvable")
        r = await db.file_attente_ecrans.update_one({"id": identifiant, "relie": True}, {"$set": {**reglages, "modifie_par": _par(user)}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Écran introuvable")
        return {"ok": True, "reglages": reglages}

    @api.delete("/admin/file-attente/ecrans/{identifiant}", tags=["File d'attente"])
    async def retirer(identifiant: str, user: dict = Depends(get_current_user)):
        _admin(user)
        r = await db.file_attente_ecrans.delete_one({"id": identifiant, "relie": True})
        if not r.deleted_count:
            raise HTTPException(status_code=404, detail="Écran introuvable")
        return {"ok": True}

    # ------------------------------------------------------------------ tickets : créer au guichet, appeler
    @api.post("/admin/file-attente/tickets", tags=["File d'attente"])
    async def ticket_guichet(payload: TicketGuichet, user: dict = Depends(get_current_user)):
        """Ticket pour une personne venue sur place (sans téléphone) : même numérotation que les tickets de Liluvine."""
        _tickets(user)
        client = await db.users.find_one({"id": payload.client_id}, {"_id": 0, "role": 1, "client_code": 1, "company": 1, "full_name": 1}) if payload.client_id else None
        if payload.client_id and not client:
            raise HTTPException(status_code=404, detail="Client introuvable")
        instant = datetime.utcnow()
        code = ta.code_client(client)
        numero = await ta.prochain_numero(db, code, instant)
        fiche = {"id": secrets.token_hex(12), "numero": numero, "code": code, "telephone": "", "client_id": payload.client_id or "", "canal": "guichet",
                 "donne_le": instant.strftime("%Y-%m-%dT%H:%M:%S"), "rappele": False, "cree_par": _par(user)}
        await db.tickets_attente.insert_one(dict(fiche))
        return {"ok": True, "ticket": fiche, "court": fa.numero_court(numero)}

    @api.post("/admin/liluvine-tickets/{identifiant}/appeler", tags=["File d'attente"])
    async def appeler(identifiant: str, payload: Appel, user: dict = Depends(get_current_user)):
        """Appelle le ticket à un guichet : il s'affiche en grand sur les écrans, avec un signal sonore. Rappeler le même ticket relance le signal."""
        _tickets(user)
        if payload.appele:
            maj = {"appele_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S"), "guichet": fa.guichet_propre(payload.guichet), "appele_par": _par(user)}
        else:
            maj = {"appele_le": "", "guichet": "", "appele_par": ""}
        r = await db.tickets_attente.update_one({"id": identifiant}, {"$set": maj})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Ticket introuvable")
        return {"ok": True, "ticket": maj}
