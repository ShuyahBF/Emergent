# routes/shumaint_distant.py — Lot 623 : parc distant de ShuMaint (voir backend/shumaint_distant.py).
#
#   Poste (publiques, clé du poste)        : POST /api/shumaint/distant/signal | /distant/resultat
#   Console ShuMaint (preuve d'abonnement) : POST /api/shumaint/console/postes | /poste | /ordre | /ordres | /annuler | /infogerance
#   SAWALI (administrateur)                : GET /api/admin/shumaint-distant/{licence} ; POST …/ordre (infogérance autorisée seulement)
# Collections : shumaint_postes_distants, shumaint_ordres.
from __future__ import annotations

import asyncio
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

import shumaint_distant as SD
import shumaint_licences as SL


class Signal(BaseModel):
    cle: str = Field(max_length=40)
    empreinte: str = Field(max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)
    tableau: Optional[dict] = None
    infogerance: bool = True        # lot 625 : réglage du poste (Paramètres de ShuMaint) ; faux = aucun ordre de SAWALI


class Resultat(BaseModel):
    cle: str = Field(max_length=40)
    empreinte: str = Field(max_length=64)
    ordre: str = Field(max_length=40)
    reussi: bool
    resultat: str = Field(default="", max_length=4000)


class Console(BaseModel):
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    operation: str = Field(default="", max_length=20)     # poste : ajouter | modifier | supprimer | regenerer
    poste_id: str = Field(default="", max_length=40)
    ordre_id: str = Field(default="", max_length=40)
    action: str = Field(default="", max_length=30)
    nom: str = Field(default="", max_length=60)
    site: str = Field(default="", max_length=60)
    autoriser: bool = False
    plan: Optional[dict] = None     # lot 625 : plan du réseau


class OrdreSawali(BaseModel):
    poste_id: str = Field(max_length=40)
    action: str = Field(max_length=30)


def setup_shumaint_distant_routes(*, db, api, get_current_user, horloge: Optional[Callable[[], datetime]] = None) -> None:
    maintenant = horloge or (lambda: datetime.now(timezone.utc))
    echecs: Dict[str, List[float]] = {}
    etat = {"index": False}
    verrou = asyncio.Lock()

    async def index_prets() -> None:
        if etat["index"]:
            return
        etat["index"] = True
        try:
            await asyncio.gather(db.shumaint_postes_distants.create_index("id", unique=True), db.shumaint_postes_distants.create_index("cle_h"),
                                 db.shumaint_postes_distants.create_index("licence_id"), db.shumaint_ordres.create_index([("poste_id", 1), ("cree_le", -1)]))
        except Exception:  # noqa: BLE001 — un index refusé ne bloque rien
            pass

    async def cle_signature():
        doc = await db.shumaint_reglages.find_one({"id": "cle"}, {"_id": 0})
        cle = SL.lire_cle((doc or {}).get("cle_chiffree"))
        if cle is None:
            raise HTTPException(status_code=503, detail="Clé de signature ShuMaint indisponible")
        return cle

    def ip_de(request: Request) -> str:
        transmis = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        return (transmis or (request.client.host if request.client else "") or "")[:60]

    async def poste_par_cle(cle: str, empreinte: str, request: Request):
        """Authentifie un poste : sa clé, puis le matériel auquel elle s'est liée à la première utilisation."""
        await index_prets()
        ip = ip_de(request)
        limite = time.time() - SL.FENETRE_ESSAIS_MIN * 60
        echecs[ip] = [t for t in echecs.get(ip, []) if t > limite]
        if len(echecs[ip]) >= SL.ESSAIS_MAX:
            raise HTTPException(status_code=429, detail="Trop d'essais depuis ce poste.")
        h = SD.empreinte_cle_poste(cle)
        poste = await db.shumaint_postes_distants.find_one({"cle_h": h}, {"_id": 0}) if h else None
        if not poste or not SL.empreinte_valide(empreinte):
            echecs[ip].append(time.time())
            raise HTTPException(status_code=404, detail="Clé de poste inconnue.")
        if poste.get("empreinte") and poste["empreinte"] != empreinte:
            raise HTTPException(status_code=409, detail="Cette clé est déjà utilisée par un autre ordinateur : régénérez-la.")
        licence = await db.shumaint_licences.find_one({"id": poste["licence_id"]}, {"_id": 0})
        refus = SD.parc_actif(licence or {}, maintenant().date())
        if refus:
            raise HTTPException(status_code=403, detail=refus)
        return poste, licence

    async def licence_console(d: Console) -> dict:
        """La console présente la preuve SIGNÉE de son abonnement, liée à son poste ou à sa clé USB, et vérifiée ces 7 derniers jours."""
        await index_prets()
        champs = SL.lire_preuve(d.preuve)
        if not champs or not SL.signature_valide(d.preuve, d.signature, await cle_signature()):
            raise HTTPException(status_code=401, detail="Preuve d'abonnement refusée : activez ShuMaint sur ce poste.")
        actuelle = d.empreinte_cle if champs["mode"] == "cle" else d.empreinte_poste
        licence = await db.shumaint_licences.find_one({"id": champs["licence"]}, {"_id": 0})
        if actuelle != champs["empreinte"] or not licence or not any(a.get("empreinte") == actuelle for a in (licence.get("activations") or [])):
            raise HTTPException(status_code=401, detail="Ce poste n'est plus rattaché à la licence.")
        try:
            emise = datetime.strptime(champs["emise"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=401, detail="Preuve d'abonnement refusée.")
        if maintenant() - emise > timedelta(days=7):
            raise HTTPException(status_code=401, detail="Abonnement à revérifier : ouvrez la page « Abonnement » avec Internet.")
        refus = SD.parc_actif(licence, maintenant().date())
        if refus:
            raise HTTPException(status_code=403, detail=refus)
        return licence

    async def vue(licence: dict) -> dict:
        postes = [SD.poste_public(p) async for p in db.shumaint_postes_distants.find({"licence_id": licence["id"]}, {"_id": 0}).sort("nom", 1)]
        return {"client": licence.get("client", ""), "parc": licence.get("parc"), "formule": licence.get("formule"),
                "machines_max": int(licence.get("machines_max") or 0), "infogerance": bool(licence.get("infogerance", True)), "postes": postes,
                "actions": [{"code": c, "libelle": l} for c, (l, _) in SD.ACTIONS.items() if SD.action_permise(c, licence.get("formule"))]}

    async def poste_de(licence: dict, poste_id: str) -> dict:
        poste = await db.shumaint_postes_distants.find_one({"id": poste_id, "licence_id": licence["id"]}, {"_id": 0})
        if not poste:
            raise HTTPException(status_code=404, detail="Poste introuvable")
        return poste

    async def creer_ordre(licence: dict, poste_id: str, action: str, par: str) -> dict:
        poste = await poste_de(licence, poste_id)
        if not SD.action_permise(action, licence.get("formule")):
            raise HTTPException(status_code=403, detail="Action non permise par la formule.")
        instant = maintenant().astimezone(timezone.utc)
        async with verrou:
            attente = await db.shumaint_ordres.count_documents({"poste_id": poste["id"], "statut": "attente", "expire_le": {"$gt": instant.isoformat()}})
            if attente >= SD.ORDRES_EN_ATTENTE_MAX:
                raise HTTPException(status_code=409, detail="Trop d'opérations en attente sur ce poste.")
            ordre = {"id": "ORD-" + secrets.token_hex(8), "poste_id": poste["id"], "licence_id": licence["id"], "action": action, "statut": "attente",
                     "cree_le": instant.isoformat(), "expire_le": (instant + timedelta(hours=SD.VALIDITE_ORDRE_H)).isoformat(), "par": par[:80]}
            await db.shumaint_ordres.insert_one(dict(ordre))
        return SD.ordre_public(ordre, instant)

    async def ordres_de(poste_id: str) -> dict:
        lignes = await db.shumaint_ordres.find({"poste_id": poste_id}, {"_id": 0}).sort("cree_le", -1).to_list(30)
        return {"ordres": [SD.ordre_public(o, maintenant()) for o in lignes]}

    # ============================================================ le poste
    @api.post("/shumaint/distant/signal", tags=["ShuMaint"])
    async def signal(d: Signal, request: Request):
        poste, _ = await poste_par_cle(d.cle, d.empreinte, request)
        instant = maintenant().astimezone(timezone.utc)
        champs = {"empreinte": d.empreinte, "machine": SL.nettoyer_texte(d.machine, 60), "version": SL.nettoyer_texte(d.version, 20), "vu_le": instant.isoformat()}
        if d.tableau is not None:
            champs["tableau"] = SD.nettoyer_tableau(d.tableau)
        await db.shumaint_postes_distants.update_one({"id": poste["id"]}, {"$set": champs})
        cle = await cle_signature()
        sortie = []
        for o in await db.shumaint_ordres.find({"poste_id": poste["id"], "statut": "attente", "expire_le": {"$gt": instant.isoformat()}}, {"_id": 0}).sort("cree_le", 1).to_list(SD.ORDRES_EN_ATTENTE_MAX):
            if not d.infogerance and str(o.get("par", "")).startswith("SAWALI"):
                continue
            texte = SD.texte_ordre(ordre=o["id"], poste=poste["id"], empreinte=d.empreinte, action=o["action"], emis=datetime.fromisoformat(o["cree_le"]))
            sortie.append({"texte": texte, "signature": SL.signer(texte, cle)})
            await db.shumaint_ordres.update_one({"id": o["id"]}, {"$set": {"statut": "remis"}})     # un ordre n'est remis qu'une fois
        return {"poste": poste["nom"], "ordres": sortie}

    @api.post("/shumaint/distant/resultat", tags=["ShuMaint"])
    async def resultat(d: Resultat, request: Request):
        poste, _ = await poste_par_cle(d.cle, d.empreinte, request)
        r = await db.shumaint_ordres.update_one({"id": d.ordre, "poste_id": poste["id"], "statut": "remis"},
                                                {"$set": {"statut": "fait" if d.reussi else "echec", "resultat": SL.nettoyer_texte(d.resultat, 1000),
                                                          "fini_le": maintenant().isoformat()}})
        return {"ok": bool(r.modified_count)}

    # ============================================================ la console dans ShuMaint (administrateur du client)
    @api.post("/shumaint/console/postes", tags=["ShuMaint"])
    async def console_postes(d: Console):
        return await vue(await licence_console(d))

    @api.post("/shumaint/console/poste", tags=["ShuMaint"])
    async def console_poste(d: Console):
        licence = await licence_console(d)
        nom = SL.nettoyer_texte(d.nom, 60)
        site = SL.nettoyer_texte(d.site, 60) if licence.get("parc") == "multisites" else ""     # « Réseau local » = un seul site
        cle = ""
        if d.operation == "ajouter":
            if not nom:
                raise HTTPException(status_code=422, detail="Donnez un nom au poste.")
            async with verrou:
                if await db.shumaint_postes_distants.count_documents({"licence_id": licence["id"]}) >= int(licence.get("machines_max") or 0):
                    raise HTTPException(status_code=409, detail=f"Nombre maximal de machines atteint ({licence.get('machines_max') or 0}).")
                cle = SD.generer_cle_poste()
                await db.shumaint_postes_distants.insert_one({"id": "PST-" + secrets.token_hex(6), "licence_id": licence["id"], "nom": nom, "site": site,
                                                              "cle_h": SD.empreinte_cle_poste(cle), "empreinte": "", "cree_le": maintenant().isoformat()})
        else:
            poste = await poste_de(licence, d.poste_id)
            if d.operation == "modifier":
                if not nom:
                    raise HTTPException(status_code=422, detail="Donnez un nom au poste.")
                await db.shumaint_postes_distants.update_one({"id": poste["id"]}, {"$set": {"nom": nom, "site": site}})
            elif d.operation == "regenerer":
                cle = SD.generer_cle_poste()      # l'ancienne clé cesse de fonctionner ; la liaison au matériel est oubliée
                await db.shumaint_postes_distants.update_one({"id": poste["id"]}, {"$set": {"cle_h": SD.empreinte_cle_poste(cle), "empreinte": ""}})
            elif d.operation == "supprimer":
                await asyncio.gather(db.shumaint_postes_distants.delete_one({"id": poste["id"]}), db.shumaint_ordres.delete_many({"poste_id": poste["id"]}))
            else:
                raise HTTPException(status_code=422, detail="Opération inconnue.")
        return {**await vue(licence), "cle": cle}

    @api.post("/shumaint/console/ordre", tags=["ShuMaint"])
    async def console_ordre(d: Console):
        licence = await licence_console(d)
        return await creer_ordre(licence, d.poste_id, d.action, "administrateur du client")

    @api.post("/shumaint/console/ordres", tags=["ShuMaint"])
    async def console_ordres(d: Console):
        licence = await licence_console(d)
        return await ordres_de((await poste_de(licence, d.poste_id))["id"])

    @api.post("/shumaint/console/annuler", tags=["ShuMaint"])
    async def console_annuler(d: Console):
        licence = await licence_console(d)
        r = await db.shumaint_ordres.update_one({"id": d.ordre_id, "licence_id": licence["id"], "statut": "attente"}, {"$set": {"statut": "annule"}})
        return {"ok": bool(r.modified_count)}

    @api.post("/shumaint/console/infogerance", tags=["ShuMaint"])
    async def console_infogerance(d: Console):
        """Le CLIENT, et lui seul, autorise ou retire l'infogérance par SAWALI. Retirer annule aussi les ordres SAWALI en attente."""
        licence = await licence_console(d)
        await db.shumaint_licences.update_one({"id": licence["id"]}, {"$set": {"infogerance": d.autoriser, "infogerance_le": maintenant().isoformat()}})
        if not d.autoriser:
            await db.shumaint_ordres.update_many({"licence_id": licence["id"], "statut": "attente", "par": {"$regex": "^SAWALI"}}, {"$set": {"statut": "annule"}})
        return await vue({**licence, "infogerance": d.autoriser})

    @api.post("/shumaint/console/plan", tags=["ShuMaint"])
    async def console_plan(d: Console):
        """Lot 625 — plan du réseau du client : lu, ou enregistré (borné et nettoyé) quand `plan` est fourni."""
        licence = await licence_console(d)
        if d.operation == "enregistrer":
            plan = SD.nettoyer_plan(d.plan)
            await db.shumaint_licences.update_one({"id": licence["id"]}, {"$set": {"plan_reseau": plan, "plan_le": maintenant().isoformat()}})
            return {"plan": plan}
        return {"plan": licence.get("plan_reseau") or {"noeuds": [], "liens": []}}

    # ============================================================ SAWALI (administrateur)
    async def licence_admin(licence_id: str, user: dict) -> dict:
        if user.get("role") not in ("admin", "super_admin"):
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs")
        licence = await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0})
        if not licence:
            raise HTTPException(status_code=404, detail="Licence introuvable")
        return licence

    @api.get("/admin/shumaint-distant/{licence_id}", tags=["ShuMaint"])
    async def admin_vue(licence_id: str, user: dict = Depends(get_current_user)):
        licence = await licence_admin(licence_id, user)
        resultat = await vue(licence)
        # Lot 640 : identifiant de machine de chaque poste, pour ouvrir son historique de documents (l'empreinte ne sort pas)
        postes, machines = await asyncio.gather(
            db.shumaint_postes_distants.find({"licence_id": licence["id"]}, {"_id": 0, "id": 1, "empreinte": 1}).to_list(2000),
            db.shumaint_machines.find({}, {"_id": 0, "id": 1, "empreinte": 1}).to_list(5000))
        fiches = {m.get("empreinte"): m["id"] for m in machines}
        de_poste = {p["id"]: fiches.get(p.get("empreinte"), "") for p in postes if p.get("empreinte")}
        for p in resultat["postes"]:
            p["machine_id"] = de_poste.get(p["id"], "")
        return resultat

    @api.get("/admin/shumaint-distant/{licence_id}/postes/{poste_id}/ordres", tags=["ShuMaint"])
    async def admin_ordres(licence_id: str, poste_id: str, user: dict = Depends(get_current_user)):
        await poste_de(await licence_admin(licence_id, user), poste_id)
        return await ordres_de(poste_id)

    @api.post("/admin/shumaint-distant/{licence_id}/ordre", tags=["ShuMaint"])
    async def admin_ordre(licence_id: str, d: OrdreSawali, user: dict = Depends(get_current_user)):
        licence = await licence_admin(licence_id, user)
        refus = SD.parc_actif(licence, maintenant().date())
        if refus:
            raise HTTPException(status_code=403, detail=refus)
        if not licence.get("infogerance", True):
            raise HTTPException(status_code=403, detail="Le client n'a pas autorisé l'infogérance par SAWALI.")
        return await creer_ordre(licence, d.poste_id, d.action, "SAWALI " + str(user.get("email") or user.get("id") or ""))
