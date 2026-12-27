# shumaint_machines.py — Lot 610 : MACHINES ShuMaint rattachées à un client, et leurs MESURES DE MAINTENANCE.
#
# Demande du propriétaire (24/12/2026) : « toutes ces mesures de maintenance seront transmises à SAWALI si du côté de SAWALI,
# un client/tenant est associé à la machine ».
#
# En résumé (pour un développeur WinDev) :
#   1. ShuMaint annonce le poste (nom, système, version, empreinte) : POST /shumaint/machine. SAWALI répond « associe » oui / non.
#   2. L'administrateur rattache la machine à un client (rubrique ShuMaint des Paramètres).
#   3. Seulement alors, les mesures envoyées (état des disques, batterie, opérations) sont gardées : POST /shumaint/mesures.
# Ce que le poste dit de lui est DÉCLARÉ : nettoyé, borné, jamais exécuté. Rien n'est gardé d'une machine non rattachée, hormis son annonce.
from __future__ import annotations

import asyncio
import base64
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

import shumaint_licences as SL
import shumaint_parc as SP

MACHINES_MAX = 5000              # au-delà, les nouvelles annonces sont refusées (protège la base)
MESURES_PAR_MACHINE = 500        # les plus anciennes sont effacées
APPELS_PAR_HEURE = 240           # par adresse IP
CATEGORIES = ("etat", "batterie", "operation")


class Annonce(BaseModel):
    empreinte: str = Field(min_length=64, max_length=64)
    machine: str = Field(default="", max_length=80)
    systeme: str = Field(default="", max_length=120)
    version: str = Field(default="", max_length=20)
    materiel: Optional[Dict[str, Any]] = None      # lot 622 : fabricant, modèle, n° de série, MAC, IP, portable


class Mesure(Annonce):
    categorie: str = Field(max_length=20)
    donnees: Dict[str, Any] = Field(default_factory=dict)


# Lot 620 — ARCHIVE D'UNE SESSION : tout ce qui a été fait pendant un lancement de ShuMaint, signé par la clé du poste.
class Session(Annonce):
    session: str = Field(pattern=r"^\d{8}-\d{6}-[0-9a-f]{6}$")
    texte: str = Field(min_length=1, max_length=320000)
    signature: str = Field(max_length=800)
    module: str = Field(max_length=800)
    exposant: str = Field(max_length=16)


SESSIONS_PAR_MACHINE = 200


def signature_de_session_valide(texte: str, signature: str, module: str, exposant: str) -> bool:
    """RSA / SHA-256 : le texte reçu est bien celui que la clé annoncée a signé."""
    try:
        n = int.from_bytes(base64.b64decode(module, validate=True), "big")
        e = int.from_bytes(base64.b64decode(exposant, validate=True), "big")
        if n.bit_length() < 2048:
            return False
        rsa.RSAPublicNumbers(e, n).public_key().verify(base64.b64decode(signature, validate=True), texte.encode("utf-8"),
                                                       padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:  # noqa: BLE001 — signature fausse, clé ou base64 abîmés
        return False


# Lot 625 — RAPPORTS et DIAGRAMMES produits par ShuMaint, numérotés par le poste. Lot 640 : envoyés infogérance activée ou non, et gardés
# pour TOUTE machine (historique par machine) ; une machine sans client connu est plafonnée plus bas (envoi public).
class Rapport(Annonce):
    numero: str = Field(pattern=r"^R-[A-Z0-9\-]{8,120}$")
    type: str = Field(max_length=40)
    titre: str = Field(default="", max_length=120)
    format: str = Field(pattern="^(html|pdf|csv|doc|png)$")
    contenu: str = Field(min_length=1, max_length=2_800_000)     # base64 : 2 Mo de rapport au plus
    # Lot 636 — preuve d'abonnement du poste (facultative) : range le rapport sous sa licence, quelle que soit la formule
    preuve: str = Field(default="", max_length=2000)
    signature: str = Field(default="", max_length=1000)
    empreinte_cle: str = Field(default="", max_length=64)


# Lot 636 — un poste ShuMaint demande la liste de ses rapports, ou le contenu d'un rapport.
class DemandeRapports(BaseModel):
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    id: str = Field(default="", max_length=40)


RAPPORTS_PAR_MACHINE = 200
RAPPORTS_SANS_CLIENT = 30


class Rattachement(BaseModel):
    client_id: str = Field(default="", max_length=80)


def _nombre(v: Any, mini: float, maxi: float) -> Optional[float]:
    """Nombre borné ou None : une mesure absente ou absurde reste absente (jamais zéro)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not mini <= v <= maxi:
        return None
    return round(float(v), 2) if isinstance(v, float) else v


def nettoyer_mesure(categorie: str, donnees: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Ce qu'on garde d'une mesure ; None si elle est inexploitable."""
    if categorie == "etat":
        propre = SL.nettoyer_etat(donnees.get("disques"), donnees.get("volumes"), None)
        if not propre["disques"] and not propre["volumes"]:
            return None
        return {"disques": propre["disques"], "volumes": propre["volumes"], "verdict": SL.pire_verdict(propre["disques"])}
    if categorie == "batterie":
        niveau = _nombre(donnees.get("niveau"), 0, 100)
        if niveau is None:
            return None
        paliers = []
        for p in (donnees.get("paliers") if isinstance(donnees.get("paliers"), list) else [])[-200:]:
            if not isinstance(p, dict):
                continue
            de, a, minutes = _nombre(p.get("de"), 1, 100), _nombre(p.get("a"), 0, 99), _nombre(p.get("min"), 0, 10000)
            if de is not None and a is not None and minutes is not None and de > a:
                paliers.append({"t": SL.nettoyer_texte(p.get("t"), 19), "de": de, "a": a, "min": minutes})
        return {"niveau": niveau, "secteur": donnees.get("secteur") is True, "sante": _nombre(donnees.get("sante"), 0, 100),
                "cycles": _nombre(donnees.get("cycles"), 0, 100000), "autonomie_min": _nombre(donnees.get("autonomie_min"), 0, 100000),
                "capacite_origine": _nombre(donnees.get("capacite_origine"), 1, 10 ** 9),
                "capacite_actuelle": _nombre(donnees.get("capacite_actuelle"), 1, 10 ** 9), "paliers": paliers}
    nom = SL.nettoyer_texte(donnees.get("nom"), 200)
    return {"nom": nom, "resultat": SL.nettoyer_texte(donnees.get("resultat"), 300)} if nom else None


def setup_shumaint_machines_routes(*, db, api, get_current_user, horloge: Optional[Callable[[], datetime]] = None) -> None:
    maintenant = horloge or (lambda: datetime.now(timezone.utc))
    machines, mesures, sessions = db.shumaint_machines, db.shumaint_mesures, db.shumaint_sessions
    appels: Dict[str, List[float]] = {}
    etat = {"index": False}

    async def index_prets() -> None:
        if etat["index"]:
            return
        etat["index"] = True
        try:
            await asyncio.gather(machines.create_index("empreinte", unique=True), machines.create_index("id", unique=True),
                                 mesures.create_index([("machine_id", 1), ("le", -1)]),
                                 sessions.create_index([("machine_id", 1), ("session", 1)], unique=True),
                                 db.shumaint_rapports.create_index([("licence_id", 1), ("recu_le", -1)]),
                                 db.shumaint_rapports.create_index([("machine_id", 1), ("numero", 1), ("format", 1)]))
        except Exception:  # noqa: BLE001 — un index refusé ne bloque jamais une mesure
            pass

    def admin(user: dict) -> None:
        if user.get("role") not in ("admin", "super_admin"):
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs")

    def limiter(request: Request) -> None:
        ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "")
        recents = [t for t in appels.get(ip, []) if t > time.time() - 3600]
        if len(recents) >= APPELS_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop d'envois : réessayez plus tard.")
        appels[ip] = recents + [time.time()]

    verrous: Dict[str, asyncio.Lock] = {}

    async def reporter(fiche: dict, operation: Optional[dict] = None) -> None:
        """Lot 622 : parc du client. Un échec ici n'empêche jamais de garder la mesure."""
        try:
            async with verrous.setdefault(fiche["id"], asyncio.Lock()):      # deux envois ensemble : un seul équipement
                if operation:
                    await SP.reporter_operation(db, fiche, operation, maintenant())
                numero = (await SP.equipement(db, fiche, maintenant()))["numero_inventaire"]
            await machines.update_one({"id": fiche["id"]}, {"$set": {"inventaire": numero}})
        except Exception:  # noqa: BLE001
            logging.getLogger("shumaint").exception("Report au parc impossible")

    async def noter(d: Annonce) -> dict:
        """Enregistre ou rafraîchit l'annonce d'un poste et rend sa fiche."""
        if not SL.empreinte_valide(d.empreinte):
            raise HTTPException(status_code=422, detail="Empreinte du poste invalide")
        await index_prets()
        champs = {"machine": SL.nettoyer_texte(d.machine, 60), "systeme": SL.nettoyer_texte(d.systeme, 100),
                  "version": SL.nettoyer_texte(d.version, 20), "vu_le": maintenant().isoformat()}
        materiel = SP.nettoyer_materiel(d.materiel)
        if materiel:                                            # un ancien ShuMaint n'efface pas ce qui est connu
            champs["materiel"] = materiel
        fiche = await machines.find_one({"empreinte": d.empreinte}, {"_id": 0})
        if fiche:
            await machines.update_one({"id": fiche["id"]}, {"$set": champs})
            return {**fiche, **champs}
        if await machines.count_documents({}) >= MACHINES_MAX:
            raise HTTPException(status_code=429, detail="Trop de postes annoncés")
        fiche = {"id": uuid.uuid4().hex[:16], "empreinte": d.empreinte, "client_id": "", "cree_le": champs["vu_le"], **champs}
        await machines.insert_one(dict(fiche))
        return fiche

    # ---- routes de ShuMaint (publiques)
    @api.post("/shumaint/machine", tags=["ShuMaint"])
    async def annoncer(d: Annonce, request: Request):
        limiter(request)
        fiche = await noter(d)
        _, nom = await client_de(fiche)
        return {"associe": bool(fiche.get("client_id")), **({"client": nom} if nom else {})}

    async def client_de(fiche: dict):
        """(identifiant, nom) du client d'un poste : machine rattachée, sinon poste inscrit dans le parc d'une licence."""
        if fiche.get("client_id"):
            c = await db.users.find_one({"id": fiche["client_id"]}, {"_id": 0, "company": 1, "full_name": 1})
            return fiche["client_id"], (c or {}).get("company") or (c or {}).get("full_name") or ""
        poste = await db.shumaint_postes_distants.find_one({"empreinte": fiche["empreinte"]}, {"_id": 0, "licence_id": 1})
        if poste:
            lic = await db.shumaint_licences.find_one({"id": poste["licence_id"]}, {"_id": 0, "client": 1})
            return "licence:" + poste["licence_id"], (lic or {}).get("client", "")
        return "", ""

    async def licence_prouvee(preuve: str, signature: str, empreinte_poste: str, empreinte_cle: str) -> Optional[dict]:
        """Lot 636 — licence ACTIVE d'une preuve signée par nous et présentée par le bon poste (ou la bonne clé USB) ; sinon None."""
        champs = SL.lire_preuve(preuve) if preuve else None
        if not champs:
            return None
        reglage = await db.shumaint_reglages.find_one({"id": "cle"}, {"_id": 0})
        cle = SL.lire_cle((reglage or {}).get("cle_chiffree"))
        if cle is None or not SL.signature_valide(preuve, signature, cle):
            return None
        actuelle = empreinte_cle if champs["mode"] == "cle" else empreinte_poste
        if actuelle != champs["empreinte"]:
            return None
        licence = await db.shumaint_licences.find_one({"id": champs["licence"]}, {"_id": 0})
        if not licence or not any(a.get("empreinte") == actuelle for a in (licence.get("activations") or [])):
            return None
        return licence if SL.etat_licence(licence, maintenant().date()) == "active" else None

    async def rapports_visibles(d: DemandeRapports, request: Request) -> Dict[str, Any]:
        """Lot 636 — filtre des rapports qu'un poste peut voir : les siens ; en formule Entreprise, ceux de tous les postes de la licence."""
        limiter(request)
        licence = await licence_prouvee(d.preuve, d.signature, d.empreinte_poste, d.empreinte_cle)
        if licence is None:
            raise HTTPException(status_code=401, detail="Abonnement non reconnu : renouvelez-le dans la page « Abonnement ».")
        if licence.get("formule") == "entreprise":
            return {"$or": [{"licence_id": licence["id"]}, {"client_id": "licence:" + licence["id"]}]}
        if not SL.empreinte_valide(d.empreinte_poste):
            raise HTTPException(status_code=422, detail="Empreinte du poste invalide")
        return {"licence_id": licence["id"], "empreinte": d.empreinte_poste}

    @api.post("/shumaint/rapports/liste", tags=["ShuMaint"])
    async def mes_rapports(d: DemandeRapports, request: Request):
        filtre = await rapports_visibles(d, request)
        lignes = await db.shumaint_rapports.find(filtre, {"_id": 0, "id": 1, "numero": 1, "machine": 1, "type": 1, "format": 1, "octets": 1,
                                                          "recu_le": 1}).sort("recu_le", -1).to_list(500)
        return {"rapports": lignes}

    @api.post("/shumaint/rapports/lire", tags=["ShuMaint"])
    async def mon_rapport(d: DemandeRapports, request: Request):
        filtre = await rapports_visibles(d, request)
        r = await db.shumaint_rapports.find_one({"$and": [{"id": d.id}, filtre]}, {"_id": 0, "numero": 1, "format": 1, "contenu": 1})
        if not r:
            raise HTTPException(status_code=404, detail="Rapport introuvable")
        return r

    @api.post("/shumaint/rapport", tags=["ShuMaint"])
    async def recevoir_rapport(d: Rapport, request: Request):
        """Lot 625 — un rapport renvoyé sous le même numéro remplace le précédent. Lot 640 : gardé même sans client connu (30 au plus)."""
        limiter(request)
        fiche = await noter(d)
        client_id, nom = await client_de(fiche)
        licence = await licence_prouvee(d.preuve, d.signature, d.empreinte, d.empreinte_cle)
        if not client_id and licence is not None:                 # lot 636 : toutes les formules, rangé sous la licence
            client_id, nom = "licence:" + licence["id"], licence.get("client", "")
        try:
            octets = len(base64.b64decode(d.contenu, validate=True))
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="Rapport illisible")
        heure = maintenant().isoformat()
        materiel = fiche.get("materiel") or {}
        await db.shumaint_rapports.update_one(
            {"machine_id": fiche["id"], "numero": d.numero, "format": d.format},      # lot 636 : un même rapport peut exister en PDF et en HTML
            {"$set": {**({"licence_id": licence["id"]} if licence is not None else {}), "empreinte": fiche["empreinte"], "client_id": client_id, "client": nom, "machine": fiche.get("machine", ""), "mac": materiel.get("mac", ""), "type": SL.nettoyer_texte(d.type, 40),
                      "titre": SL.nettoyer_texte(d.titre, 120), "format": d.format, "contenu": d.contenu, "octets": octets, "recu_le": heure},
             "$setOnInsert": {"id": uuid.uuid4().hex, "cree_le": heure}}, upsert=True)
        trop = await db.shumaint_rapports.find({"machine_id": fiche["id"]}, {"_id": 0, "id": 1}).sort("cree_le", -1).skip(RAPPORTS_PAR_MACHINE if client_id else RAPPORTS_SANS_CLIENT).to_list(50)
        if trop:
            await db.shumaint_rapports.delete_many({"id": {"$in": [r["id"] for r in trop]}})
        return {"associe": bool(client_id)}

    @api.get("/admin/shumaint-machines/{machine_id}/documents", tags=["ShuMaint"])
    async def documents_machine(machine_id: str, user: dict = Depends(get_current_user)):
        """Lot 640 — historique des rapports et diagrammes d'une machine, du plus récent au plus ancien (sans les contenus)."""
        admin(user)
        lignes = await db.shumaint_rapports.find({"machine_id": machine_id}, {"_id": 0, "contenu": 0}).sort("recu_le", -1).to_list(RAPPORTS_PAR_MACHINE)
        return {"documents": lignes}

    @api.get("/admin/shumaint-rapports", tags=["ShuMaint"])
    async def lire_rapports(user: dict = Depends(get_current_user)):
        admin(user)
        lignes = await db.shumaint_rapports.find({}, {"_id": 0, "contenu": 0}).sort("recu_le", -1).to_list(500)
        return {"rapports": lignes}

    @api.get("/admin/shumaint-rapports/{rapport_id}", tags=["ShuMaint"])
    async def lire_rapport(rapport_id: str, user: dict = Depends(get_current_user)):
        """Le contenu est remis en base64 pour TÉLÉCHARGEMENT : il vient d'un poste, SAWALI ne l'affiche jamais dans sa propre page."""
        admin(user)
        r = await db.shumaint_rapports.find_one({"id": rapport_id}, {"_id": 0})
        if not r:
            raise HTTPException(status_code=404, detail="Rapport introuvable")
        return r

    @api.post("/shumaint/mesures", tags=["ShuMaint"])
    async def recevoir(d: Mesure, request: Request):
        limiter(request)
        if d.categorie not in CATEGORIES:
            raise HTTPException(status_code=422, detail="Catégorie inconnue")
        fiche = await noter(d)
        if not fiche.get("client_id"):
            return {"associe": False}
        propre = nettoyer_mesure(d.categorie, d.donnees)
        if propre is None:
            raise HTTPException(status_code=422, detail="Mesure inexploitable")
        await mesures.insert_one({"id": uuid.uuid4().hex, "machine_id": fiche["id"], "client_id": fiche["client_id"],
                                  "categorie": d.categorie, "donnees": propre, "le": maintenant().isoformat()})
        trop = await mesures.find({"machine_id": fiche["id"]}, {"_id": 0, "id": 1}).sort("le", -1).skip(MESURES_PAR_MACHINE).to_list(50)
        if trop:
            await mesures.delete_many({"id": {"$in": [m["id"] for m in trop]}})
        if d.categorie == "operation":
            await reporter(fiche, propre)
        return {"associe": True}

    @api.post("/shumaint/session", tags=["ShuMaint"])
    async def recevoir_session(d: Session, request: Request):
        """Lot 620 : archive signée d'une session. Gardée seulement pour une machine rattachée ; renvoyée, elle remplace la précédente."""
        limiter(request)
        fiche = await noter(d)
        if not fiche.get("client_id"):
            return {"associe": False}
        if not signature_de_session_valide(d.texte, d.signature, d.module, d.exposant):
            raise HTTPException(status_code=422, detail="Signature de la session refusée")
        cle = d.module + ":" + d.exposant
        if not fiche.get("cle_session"):
            # La première clé reçue devient celle du poste ; une autre clé ensuite sera signalée (jamais refusée : disque réinstallé)
            await machines.update_one({"id": fiche["id"]}, {"$set": {"cle_session": cle}})
        heure = maintenant().isoformat()
        await sessions.update_one(
            {"machine_id": fiche["id"], "session": d.session},
            {"$set": {"client_id": fiche["client_id"], "texte": d.texte, "lignes": d.texte.count("\n") + 1, "signature": d.signature,
                      "cle_publique": cle, "cle_changee": bool(fiche.get("cle_session")) and fiche["cle_session"] != cle,
                      "terminee": "|FIN|" in d.texte, "recue_le": heure},
             "$setOnInsert": {"premiere_reception": heure}}, upsert=True)
        trop = await sessions.find({"machine_id": fiche["id"]}, {"_id": 0, "session": 1}).sort("session", -1).skip(SESSIONS_PAR_MACHINE).to_list(50)
        if trop:
            await sessions.delete_many({"machine_id": fiche["id"], "session": {"$in": [s["session"] for s in trop]}})
        return {"associe": True}

    # ---- écran d'administration
    @api.get("/admin/shumaint-machines", tags=["ShuMaint"])
    async def lire(user: dict = Depends(get_current_user)):
        """Machines, clients à qui les rattacher, nombres de mesures et de documents : lectures EN PARALLÈLE."""
        admin(user)
        liste, comptes, nombres, docs = await asyncio.gather(
            machines.find({}, {"_id": 0, "empreinte": 0, "cle_session": 0}).sort("vu_le", -1).to_list(2000),
            db.users.find({"role": "client", "parent_client_id": {"$in": [None, ""]}, "tracked_user_id": {"$in": [None, ""]}},
                          {"_id": 0, "id": 1, "full_name": 1, "company": 1}).to_list(3000),
            mesures.aggregate([{"$group": {"_id": "$machine_id", "n": {"$sum": 1}}}]).to_list(5000),
            db.shumaint_rapports.aggregate([{"$group": {"_id": "$machine_id", "n": {"$sum": 1}}}]).to_list(5000))
        clients = sorted(({"id": c["id"], "nom": c.get("company") or c.get("full_name") or "(sans nom)"} for c in comptes), key=lambda c: c["nom"].lower())
        noms = {c["id"]: c["nom"] for c in clients}
        total = {n["_id"]: n["n"] for n in nombres}
        documents = {n["_id"]: n["n"] for n in docs}
        for m in liste:
            m["client"] = noms.get(m.get("client_id"), "")
            m["mesures"] = total.get(m["id"], 0)
            m["documents"] = documents.get(m["id"], 0)
        return {"machines": liste, "clients": clients}

    async def _machine(ident: str) -> dict:
        fiche = await machines.find_one({"id": ident}, {"_id": 0, "empreinte": 0, "cle_session": 0})
        if not fiche:
            raise HTTPException(status_code=404, detail="Machine inconnue")
        return fiche

    @api.put("/admin/shumaint-machines/{ident}", tags=["ShuMaint"])
    async def rattacher(ident: str, d: Rattachement, user: dict = Depends(get_current_user)):
        admin(user)
        await _machine(ident)
        if d.client_id and not await db.users.find_one({"id": d.client_id, "role": "client"}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=422, detail="Client inconnu")
        await machines.update_one({"id": ident}, {"$set": {"client_id": d.client_id, "rattache_le": maintenant().isoformat(),
                                                           "rattache_par": user.get("email") or ""}, "$unset": {"inventaire": ""}})
        if d.client_id:                                         # lot 622 : l'équipement entre tout de suite à l'inventaire
            await reporter(await _machine(ident))
        return {"ok": True}

    @api.get("/admin/shumaint-machines/{ident}/mesures", tags=["ShuMaint"])
    async def lire_mesures(ident: str, user: dict = Depends(get_current_user)):
        """Mesures du client ACTUEL seulement : une machine qui change de client ne montre pas les mesures de l'ancien."""
        admin(user)
        fiche = await _machine(ident)
        lignes = await mesures.find({"machine_id": ident, "client_id": fiche.get("client_id") or "-"}, {"_id": 0, "machine_id": 0}).sort("le", -1).to_list(MESURES_PAR_MACHINE)
        return {"mesures": lignes}

    @api.get("/admin/shumaint-machines/{ident}/sessions", tags=["ShuMaint"])
    async def lire_sessions(ident: str, user: dict = Depends(get_current_user)):
        admin(user)
        fiche = await _machine(ident)
        lignes = await sessions.find({"machine_id": ident, "client_id": fiche.get("client_id") or "-"},
                                     {"_id": 0, "session": 1, "lignes": 1, "terminee": 1, "cle_changee": 1, "recue_le": 1}).sort("session", -1).to_list(SESSIONS_PAR_MACHINE)
        return {"sessions": lignes}

    @api.get("/admin/shumaint-machines/{ident}/sessions/{session}", tags=["ShuMaint"])
    async def lire_session(ident: str, session: str, user: dict = Depends(get_current_user)):
        admin(user)
        fiche = await _machine(ident)
        s = await sessions.find_one({"machine_id": ident, "session": session, "client_id": fiche.get("client_id") or "-"}, {"_id": 0, "machine_id": 0})
        if not s:
            raise HTTPException(status_code=404, detail="Session inconnue")
        return s

    @api.delete("/admin/shumaint-machines/{ident}", tags=["ShuMaint"])
    async def supprimer(ident: str, user: dict = Depends(get_current_user)):
        admin(user)
        await _machine(ident)
        await asyncio.gather(machines.delete_one({"id": ident}), mesures.delete_many({"machine_id": ident}), sessions.delete_many({"machine_id": ident}))
        return {"ok": True}
