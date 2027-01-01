# routes/cad.py — Lot 698 : comptes abonnés au contrôle à distance, rattachement des appareils (streamer) et identité des appareils.
# Sécurité : un appareil ne se rattache que depuis lui-même, avec un code envoyé au numéro WhatsApp du compte ; il reçoit un jeton
# propre (seule son empreinte est gardée), révocable appareil par appareil. Les réponses ne disent pas si un numéro est abonné.
import asyncio
import hashlib
import logging
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import cad as R

logger = logging.getLogger(__name__)
EN_TETE = "x-cad-appareil"
EN_TETE_PILOTE = "x-cad-pilote"      # lot 700 : abonné qui PILOTE ses appareils (jeton de 12 heures, obtenu par code WhatsApp)
PILOTE_HEURES = 12
PILOTE_JOURS_MEMORISE = 10    # lot 704 : poste mémorisé (WhatsApp n'est demandé que la première fois)
APPAIRAGE_S = 600             # lot 704 : code d'ajout d'un appareil affiché par un poste déjà connecté


def empreinte(valeur: str) -> str:
    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


async def identifier_appareil(db, jeton: str) -> Optional[Dict[str, Any]]:
    """L'identité d'un appareil pour le contrôle à distance, ou None (jeton inconnu, appareil retiré, abonnement inactif)."""
    if not jeton:
        return None
    a = await db.cad_appareils.find_one({"jeton_h": empreinte(jeton), "actif": True}, {"_id": 0})
    if not a:
        return None
    compte = await db.cad_comptes.find_one({"id": a.get("compte_id")}, {"_id": 0})
    if R.etat_compte(compte, _maintenant().date()) != "actif":
        return None
    # Lot 705 : un appareil peut être un PC Windows ; lui seul peut autoriser l'accès sans surveillance
    windows = a.get("type") == "windows"
    return {"type": "client", "type_poste": "windows" if windows else "android", "code": R.code_compte(compte["id"]),
            "libelle": compte.get("nom"), "sans_surveillance": bool(windows and a.get("sans_surveillance")), "appareil": a}


async def appareil_utilisable(db, appareil_id: str) -> bool:
    """L'appareil est-il toujours rattaché à un abonnement actif ? (vérifié au moment de la demande de prise en main)"""
    a = await db.cad_appareils.find_one({"id": appareil_id, "actif": True}, {"_id": 0, "compte_id": 1})
    if not a:
        return False
    compte = await db.cad_comptes.find_one({"id": a.get("compte_id")}, {"_id": 0})
    return R.etat_compte(compte, _maintenant().date()) == "actif"


_index_faits = False


async def assurer_index(db) -> None:
    """Lot 706 : index des lectures de « Mes appareils » (jamais de parcours complet d'une collection). Une seule fois."""
    global _index_faits
    if _index_faits:
        return
    _index_faits = True
    try:
        await asyncio.gather(
            db.cad_pilotes.create_index("jeton_h"),
            db.cad_comptes.create_index("id"),
            db.cad_appareils.create_index([("compte_id", 1), ("actif", 1)]),
            db.support_loois_postes.create_index("cle_client_code"),
        )
    except Exception as exc:  # noqa: BLE001 — une base sans index reste utilisable
        _index_faits = False
        logger.warning("[cad] index : %s", type(exc).__name__)


TECHNICIENS_MAX = 5      # lot 718 : techniciens autorisés par abonnement (titulaire compris), 1 par défaut


def techniciens_autorises(compte: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Les numéros autorisés EN PLUS du titulaire, dans la limite réglée (un plafond abaissé écarte les derniers ajoutés)."""
    limite = max(1, min(TECHNICIENS_MAX, int(compte.get("techniciens_max") or 1)))
    return list(compte.get("techniciens") or [])[:limite - 1]


async def compte_du_numero(db, numero: str) -> Optional[Dict[str, Any]]:
    """L'abonnement que ce numéro peut piloter : le sien, sinon celui qui l'a autorisé comme technicien."""
    if not numero:
        return None
    compte = await db.cad_comptes.find_one({"telephone": numero}, {"_id": 0})
    if compte:
        return compte
    for c in await db.cad_comptes.find({"techniciens.numero": numero}, {"_id": 0}).to_list(20):
        if any(t.get("numero") == numero for t in techniciens_autorises(c)):
            return c
    return None


async def identifier_pilote(db, jeton: str) -> Optional[Dict[str, Any]]:
    """Le compte abonné qui pilote, ou None (jeton inconnu ou périmé, abonnement inactif)."""
    if not jeton:
        return None
    s = await db.cad_pilotes.find_one({"jeton_h": empreinte(jeton)}, {"_id": 0})
    if not s or _maintenant().isoformat() > s.get("expire_le", ""):
        return None
    compte = await db.cad_comptes.find_one({"id": s.get("compte_id")}, {"_id": 0})
    if R.etat_compte(compte, _maintenant().date()) != "actif":
        return None
    # Lot 718 : un technicien retiré perd son accès tout de suite ; seul le titulaire gère l'abonnement
    numero = s.get("numero") or compte.get("telephone")
    technicien = next((t for t in techniciens_autorises(compte) if t.get("numero") == numero), None)
    if numero != compte.get("telephone") and not technicien:
        return None
    return {**compte, "_titulaire": not technicien, "_technicien": (technicien or {}).get("nom") or ""}


async def _envoyer_code_whatsapp(db, numero: str, code: str, usage: str = "rattacher") -> bool:
    """Code envoyé par la ligne de SAWALI : modèle d'authentification, sinon modèle de la Transmission universelle, sinon texte
    libre si la fenêtre de 24 h est ouverte. Un numéro en liste noire ne reçoit rien."""
    import httpx
    import liste_noire_wa
    from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
    if await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    but = "rattacher CET appareil à votre abonnement" if usage == "rattacher" else "CONTRÔLER À DISTANCE les appareils de votre abonnement"
    texte = (f"SAWALI Assistance — votre code : {code}\nIl sert à {but}. "
             "Ne le communiquez à personne : quelqu'un qui le demande cherche à voir votre écran.")

    def modele(nom: str, langue: str, composants: list) -> dict:
        return {"messaging_product": "whatsapp", "to": numero, "type": "template",
                "template": {"name": nom, "language": {"code": langue}, "components": composants}}

    essais: List[dict] = []
    otp = (s.get("wa_otp_template") or "").strip()
    if otp:
        langue = (s.get("wa_otp_template_lang") or "fr").strip() or "fr"
        corps = [{"type": "body", "parameters": [{"type": "text", "text": code}]}]
        bouton = {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]}
        essais += [modele(otp, langue, corps + [bouton]), modele(otp, langue, corps)]
    transmission = (s.get("liluvine_transmission_modele") or "").strip()
    if transmission:
        valeurs = [date_heure_affichee(_maintenant()), "Code SAWALI Assistance", texte_variable(texte)]
        essais.append(modele(transmission, (s.get("liluvine_transmission_langue") or "fr").strip() or "fr",
                             [{"type": "body", "parameters": [{"type": "text", "text": v} for v in valeurs]}]))
    if await fenetre_ouverte(db, numero, _maintenant()):
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps_envoi in essais:
            try:
                r = await client.post(f"https://graph.facebook.com/v21.0/{ligne}/messages", json=corps_envoi,
                                      headers={"Authorization": f"Bearer {jeton}"})
                if r.status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[cad] envoi du code : %s", type(exc).__name__)
    return False


class Numero(BaseModel):
    telephone: str = Field(max_length=25)


class Entree(BaseModel):
    telephone: str = Field(max_length=25)
    code: str = Field(max_length=10)


class EntreePilote(Entree):
    memoriser: bool = True
    poste: str = Field(default="", max_length=80)     # « Chrome · Android », pour reconnaître le poste dans la liste


class Rattachement(BaseModel):
    telephone: str = Field(max_length=25)
    code: str = Field(max_length=10)
    empreinte: str = Field(min_length=16, max_length=64)     # identifiant aléatoire de l'installation
    nom: str = Field(default="", max_length=80)
    modele: str = Field(default="", max_length=80)
    android: str = Field(default="", max_length=20)
    version: str = Field(default="", max_length=20)
    systeme: str = Field(default="android", pattern="^(android|windows)$")     # lot 705
    sans_surveillance: bool = False                                            # lot 705 : PC Windows seulement


class Surveillance(BaseModel):
    sans_surveillance: bool


class Technicien(BaseModel):
    numero: str = Field(max_length=25)
    nom: str = Field(min_length=1, max_length=60)


class NouveauCompte(BaseModel):
    nom: str = Field(min_length=1, max_length=80)
    telephone: str = Field(max_length=25)
    formule: str = Field(pattern="^(basic|pro|entreprise)$")
    postes_max: int = Field(ge=1, le=R.POSTES_MAX)
    techniciens_max: int = Field(default=1, ge=1, le=TECHNICIENS_MAX)     # lot 718
    echeance: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str = Field(default="", max_length=300)


class ModificationCompte(BaseModel):
    nom: Optional[str] = Field(default=None, min_length=1, max_length=80)
    formule: Optional[str] = Field(default=None, pattern="^(basic|pro|entreprise)$")
    postes_max: Optional[int] = Field(default=None, ge=1, le=R.POSTES_MAX)
    techniciens_max: Optional[int] = Field(default=None, ge=1, le=TECHNICIENS_MAX)
    echeance: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    statut: Optional[str] = Field(default=None, pattern="^(active|revoquee)$")
    note: Optional[str] = Field(default=None, max_length=300)


def setup_cad_routes(*, db, api: APIRouter, get_current_user: Callable, envoyer_code: Optional[Callable] = None,
                     horloge: Callable[[], datetime] = _maintenant):
    envoyer = envoyer_code or (lambda numero, code: _envoyer_code_whatsapp(db, numero, code))
    appels_ip: Dict[str, List[float]] = {}

    def admin(user: dict) -> None:
        if user.get("role") not in ("admin", "super_admin"):
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs")

    def ip_de(request: Request) -> str:
        transmis = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
        return (transmis or (request.client.host if request.client else "") or "")[:60]

    async def envoi_en_fond(numero: str, code: str, usage: str, cle: str) -> None:
        try:
            if usage == "rattacher" or envoyer_code:
                ok = bool(await envoyer(numero, code))
            else:
                ok = bool(await _envoyer_code_whatsapp(db, numero, code, usage))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[cad] code : %s", type(exc).__name__)
            ok = False
        await db.cad_codes.update_one({"telephone": cle}, {"$set": {"envoi": "envoye" if ok else "echec"}})

    async def demande_de_code(brut: str, request: Request, usage: str) -> dict:
        """Demande un code. La réponse est la même que le numéro soit abonné ou non ; l'envoi part en arrière-plan."""
        numero = R.numero(brut)
        if not numero:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp non valable.")
        ip, t = ip_de(request), time.time()
        recents = [x for x in appels_ip.get(ip, []) if t - x < 3600]
        if len(recents) >= R.CODES_PAR_IP_HEURE:
            raise HTTPException(status_code=429, detail="Trop de demandes depuis cette connexion : réessayez dans une heure.")
        appels_ip[ip] = recents + [t]
        maintenant = horloge()
        cle = numero if usage == "rattacher" else f"p:{numero}"      # deux usages, deux codes distincts
        # Lot 718 : pour PILOTER, un technicien autorisé reçoit son propre code ; pour rattacher, le titulaire seul
        compte = (await db.cad_comptes.find_one({"telephone": numero}, {"_id": 0}) if usage == "rattacher"
                  else await compte_du_numero(db, numero))
        ancien = await db.cad_codes.find_one({"telephone": cle}, {"_id": 0}) or {}
        jour = maintenant.date().isoformat()
        nombre = ancien.get("nombre", 0) if ancien.get("jour") == jour else 0
        trop_tot = ancien.get("demande_le") and (maintenant - datetime.fromisoformat(ancien["demande_le"])).total_seconds() < R.CODE_DELAI_S
        # Lot 704 : un code d'ajout encore valable (affiché par le poste) n'est pas remplacé par un code WhatsApp
        en_attente = bool(ancien.get("appairage") and ancien.get("code_h") and maintenant.isoformat() <= ancien.get("expire_le", ""))
        if R.etat_compte(compte, maintenant.date()) == "actif" and not trop_tot and not en_attente and nombre < R.CODES_PAR_JOUR:
            code = f"{secrets.randbelow(1_000_000):06d}"
            await db.cad_codes.update_one({"telephone": cle}, {"$set": {
                "telephone": cle, "code_h": empreinte(numero + code), "essais": 0, "jour": jour, "nombre": nombre + 1, "appairage": False,
                "demande_le": maintenant.isoformat(), "expire_le": (maintenant + timedelta(seconds=R.CODE_VALIDITE_S)).isoformat()}}, upsert=True)
            asyncio.create_task(envoi_en_fond(numero, code, usage, cle))
        return {"ok": True, "message": "Si ce numéro a un abonnement actif, un code lui est envoyé par WhatsApp."}

    async def verifier_code(numero: str, saisi: str, cle: str) -> None:
        """Refuse (401) un code inconnu, périmé ou faux ; un code accepté ne resservira pas."""
        maintenant = horloge()
        refus = HTTPException(status_code=401, detail="Code inconnu ou périmé. Demandez un nouveau code.")
        fiche = await db.cad_codes.find_one({"telephone": cle}, {"_id": 0}) if numero else None
        if not fiche or not fiche.get("code_h") or fiche.get("essais", 0) >= R.CODE_ESSAIS or maintenant.isoformat() > fiche.get("expire_le", ""):
            raise refus
        if not secrets.compare_digest(fiche["code_h"], empreinte(numero + saisi.strip())):
            await db.cad_codes.update_one({"telephone": cle}, {"$inc": {"essais": 1}})
            raise refus

    @api.post("/cad/streamer/code", tags=["Contrôle à distance — abonnés"])
    async def demander_code(d: Numero, request: Request):
        return await demande_de_code(d.telephone, request, "rattacher")

    @api.post("/cad/pilote/code", tags=["Contrôle à distance — abonnés"])
    async def code_pilote(d: Numero, request: Request):
        return await demande_de_code(d.telephone, request, "piloter")

    @api.post("/cad/pilote/entrer", tags=["Contrôle à distance — abonnés"])
    async def entrer(d: EntreePilote, request: Request):
        numero = R.numero(d.telephone)
        await verifier_code(numero, d.code, f"p:{numero}")
        compte = await compte_du_numero(db, numero)
        if R.etat_compte(compte, horloge().date()) != "actif":
            raise HTTPException(status_code=409, detail="Cet abonnement n'est pas actif.")
        await db.cad_codes.update_one({"telephone": f"p:{numero}"}, {"$set": {"code_h": ""}})
        jeton = secrets.token_urlsafe(32)
        # Lot 704 : 10 jours sur un poste mémorisé, 12 heures sinon (la durée ne se prolonge pas à l'usage)
        duree = timedelta(days=PILOTE_JOURS_MEMORISE) if d.memoriser else timedelta(hours=PILOTE_HEURES)
        expire = (horloge() + duree).isoformat()
        await db.cad_pilotes.insert_one({"id": uuid.uuid4().hex[:12], "jeton_h": empreinte(jeton), "compte_id": compte["id"], "numero": numero,
                                         "ip": ip_de(request), "libelle": R.texte(d.poste, 80), "memorise": d.memoriser,
                                         "cree_le": horloge().isoformat(), "expire_le": expire})
        return {"jeton": jeton, "compte": R.compte_public(compte), "expire_le": expire}

    @api.post("/cad/pilote/sortir", tags=["Contrôle à distance — abonnés"])
    async def sortir(request: Request):
        await db.cad_pilotes.delete_one({"jeton_h": empreinte(request.headers.get(EN_TETE_PILOTE) or "-")})
        return {"ok": True}

    async def pilote(request: Request) -> Dict[str, Any]:
        compte = await identifier_pilote(db, request.headers.get(EN_TETE_PILOTE) or "")
        if not compte:
            raise HTTPException(status_code=401, detail="Accès expiré : saisissez un nouveau code WhatsApp.")
        return compte

    async def pilotes_valides(compte_id: str) -> list:
        lignes = await db.cad_pilotes.find({"compte_id": compte_id}, {"_id": 0, "ip": 0}).to_list(200)
        limite = horloge().isoformat()
        return sorted((x for x in lignes if x.get("expire_le", "") > limite), key=lambda x: x.get("cree_le", ""), reverse=True)

    @api.get("/cad/pilote/postes-memorises", tags=["Contrôle à distance — abonnés"])
    async def mes_postes(request: Request):
        compte = await pilote(request)
        courant = empreinte(request.headers.get(EN_TETE_PILOTE) or "-")
        return {"postes": [{"id": x.get("id"), "libelle": x.get("libelle"), "cree_le": x.get("cree_le"),
                            "expire_le": x.get("expire_le"), "courant": x.get("jeton_h") == courant}
                           for x in await pilotes_valides(compte["id"])]}

    def titulaire(compte: Dict[str, Any]) -> None:
        if not compte.get("_titulaire", True):
            raise HTTPException(status_code=403, detail="Réservé au titulaire de l'abonnement.")

    def liste_techniciens(compte: Dict[str, Any]) -> dict:
        return {"max": max(1, int(compte.get("techniciens_max") or 1)), "titulaire": compte.get("_titulaire", True),
                "techniciens": [{"numero": f"+{t.get('numero')}", "nom": t.get("nom")} for t in techniciens_autorises(compte)]}

    @api.get("/cad/pilote/techniciens", tags=["Contrôle à distance — abonnés"])
    async def mes_techniciens(request: Request):
        return liste_techniciens(await pilote(request))

    @api.post("/cad/pilote/techniciens", tags=["Contrôle à distance — abonnés"])
    async def ajouter_technicien(d: Technicien, request: Request):
        compte = await pilote(request)
        titulaire(compte)
        numero, nom = R.numero(d.numero), R.texte(d.nom, 60)
        if not numero or numero == compte.get("telephone") or not nom:
            raise HTTPException(status_code=422, detail="Saisissez le nom et un numéro WhatsApp différent du vôtre.")
        actuels = techniciens_autorises(compte)
        if any(t.get("numero") == numero for t in actuels):
            raise HTTPException(status_code=409, detail="Ce numéro est déjà autorisé.")
        if len(actuels) + 1 >= int(compte.get("techniciens_max") or 1):
            raise HTTPException(status_code=409, detail="Nombre de techniciens atteint pour cet abonnement.")
        compte["techniciens"] = actuels + [{"numero": numero, "nom": nom, "ajoute_le": horloge().isoformat()}]
        await db.cad_comptes.update_one({"id": compte["id"]}, {"$set": {"techniciens": compte["techniciens"]}})
        return liste_techniciens(compte)

    @api.delete("/cad/pilote/techniciens/{numero}", tags=["Contrôle à distance — abonnés"])
    async def retirer_technicien(numero: str, request: Request):
        compte = await pilote(request)
        titulaire(compte)
        n = R.numero(numero)
        compte["techniciens"] = [t for t in (compte.get("techniciens") or []) if t.get("numero") != n]
        await db.cad_comptes.update_one({"id": compte["id"]}, {"$set": {"techniciens": compte["techniciens"]}})
        await db.cad_pilotes.delete_many({"compte_id": compte["id"], "numero": n})     # ses postes mémorisés tombent avec
        return liste_techniciens(compte)

    @api.delete("/cad/pilote/postes-memorises/{pilote_id}", tags=["Contrôle à distance — abonnés"])
    async def oublier_poste(pilote_id: str, request: Request):
        compte = await pilote(request)
        titulaire(compte)
        await db.cad_pilotes.delete_one({"id": pilote_id, "compte_id": compte["id"]})
        return {"ok": True}

    @api.delete("/cad/pilote/appareils/{appareil_id}", tags=["Contrôle à distance — abonnés"])
    async def retirer_mon_appareil(appareil_id: str, request: Request):
        """Lot 716 — l'abonné retire lui-même un appareil de SON abonnement (perdu, vendu, hors service)."""
        compte = await pilote(request)
        titulaire(compte)
        a = await db.cad_appareils.find_one({"id": appareil_id, "compte_id": compte["id"], "actif": True}, {"_id": 0, "id": 1})
        if not a:
            raise HTTPException(status_code=404, detail="Appareil introuvable.")
        await retirer(appareil_id)
        await db.cad_appareils.update_one({"id": appareil_id}, {"$set": {"retire_par": "abonne"}})
        return {"ok": True}

    @api.post("/cad/pilote/code-ajout", tags=["Contrôle à distance — abonnés"])
    async def code_ajout(request: Request):
        """Lot 704 — code à saisir sur un nouvel appareil, sans aucun message WhatsApp (10 minutes, usage unique)."""
        compte = await pilote(request)
        titulaire(compte)
        numero, maintenant = compte["telephone"], horloge()
        code = f"{secrets.randbelow(1_000_000):06d}"
        await db.cad_codes.update_one({"telephone": numero}, {"$set": {
            "telephone": numero, "code_h": empreinte(numero + code), "essais": 0, "appairage": True,
            "expire_le": (maintenant + timedelta(seconds=APPAIRAGE_S)).isoformat()}}, upsert=True)
        return {"code": code, "telephone": f"+{numero}", "valable_s": APPAIRAGE_S}

    @api.post("/cad/streamer/rattacher", tags=["Contrôle à distance — abonnés"])
    async def rattacher(d: Rattachement, request: Request):
        numero = R.numero(d.telephone)
        maintenant = horloge()
        await verifier_code(numero, d.code, numero)
        compte = await db.cad_comptes.find_one({"telephone": numero}, {"_id": 0})
        if R.etat_compte(compte, maintenant.date()) != "actif":
            raise HTTPException(status_code=409, detail="Cet abonnement n'est pas actif.")
        actifs = await db.cad_appareils.find({"compte_id": compte["id"], "actif": True}, {"_id": 0}).to_list(R.POSTES_MAX + 1)
        meme = next((a for a in actifs if a.get("empreinte") == d.empreinte), None)
        if not meme and len(actifs) >= int(compte.get("postes_max") or 1):
            raise HTTPException(status_code=409, detail=f"Limite atteinte : {compte.get('postes_max')} appareil(s) pour cet abonnement.")
        await db.cad_codes.update_one({"telephone": numero}, {"$set": {"code_h": ""}})     # code à usage unique
        jeton = secrets.token_urlsafe(32)
        appareil = {"id": (meme or {}).get("id") or uuid.uuid4().hex[:16], "compte_id": compte["id"], "empreinte": d.empreinte,
                    "jeton_h": empreinte(jeton), "actif": True, "type": d.systeme, "nom": R.texte(d.nom, 60) or R.texte(d.modele, 60) or "Appareil",
                    "sans_surveillance": bool(d.systeme == "windows" and d.sans_surveillance),
                    "modele": R.texte(d.modele, 60), "android": R.texte(d.android, 20), "version": R.texte(d.version, 20),
                    "rattache_le": maintenant.isoformat(), "ip": ip_de(request)}
        await db.cad_appareils.update_one({"id": appareil["id"]}, {"$set": appareil}, upsert=True)
        return {"jeton": jeton, "appareil_id": appareil["id"], "compte": R.compte_public(compte)}

    async def identite(request: Request) -> Dict[str, Any]:
        i = await identifier_appareil(db, request.headers.get(EN_TETE) or "")
        if not i:
            raise HTTPException(status_code=401, detail="Cet appareil n'est plus rattaché à un abonnement actif.")
        return i

    @api.get("/cad/streamer/etat", tags=["Contrôle à distance — abonnés"])
    async def etat(i: Dict[str, Any] = Depends(identite)):
        compte = await db.cad_comptes.find_one({"id": i["appareil"]["compte_id"]}, {"_id": 0})
        return {"compte": R.compte_public(compte), "appareil_id": i["appareil"]["id"], "nom": i["appareil"].get("nom")}

    async def retirer(appareil_id: str) -> None:
        await db.cad_appareils.update_one({"id": appareil_id}, {"$set": {"actif": False, "jeton_h": "", "retire_le": horloge().isoformat()}})
        await db.support_loois_postes.delete_one({"id": f"cad-{appareil_id}"})

    @api.post("/cad/streamer/surveillance", tags=["Contrôle à distance — abonnés"])
    async def surveillance(d: Surveillance, i: Dict[str, Any] = Depends(identite)):
        # Lot 705 : réglé DEPUIS le PC lui-même (jamais à distance) ; sans effet sur un téléphone
        if i["type_poste"] != "windows":
            raise HTTPException(status_code=409, detail="Réservé aux ordinateurs Windows.")
        await db.cad_appareils.update_one({"id": i["appareil"]["id"]}, {"$set": {"sans_surveillance": d.sans_surveillance}})
        return {"sans_surveillance": d.sans_surveillance}

    @api.post("/cad/streamer/detacher", tags=["Contrôle à distance — abonnés"])
    async def detacher(i: Dict[str, Any] = Depends(identite)):
        await retirer(i["appareil"]["id"])
        return {"ok": True}

    # ============================================================ journal d'activité (lot 702)
    async def journal(du: str, au: str, compte_id: str) -> dict:
        """Les prises en main des appareils d'abonnés entre deux dates (30 derniers jours par défaut), 2000 au plus."""
        try:
            fin = date.fromisoformat(au) if au else horloge().date()
            debut = date.fromisoformat(du) if du else fin - timedelta(days=30)
        except ValueError:
            raise HTTPException(status_code=422, detail="Date non valable (AAAA-MM-JJ).")
        filtre = {"cle_client_code": R.code_compte(compte_id) if compte_id else {"$regex": "^CAD-"},
                  "cree_le": {"$gte": debut.isoformat(), "$lt": (fin + timedelta(days=1)).isoformat()}}
        seances, comptes = await asyncio.gather(
            db.controle_distance_sessions.find(filtre, {"_id": 0, "jeton_poste_h": 0, "jeton_tech_h": 0}).sort("cree_le", -1).to_list(2000),
            db.cad_comptes.find({}, {"_id": 0, "id": 1, "nom": 1}).to_list(5000))
        noms = {c["id"]: c.get("nom") for c in comptes}
        return {"du": debut.isoformat(), "au": fin.isoformat(), "lignes": [R.ligne_journal(s, noms) for s in seances]}

    @api.get("/admin/cad/journal", tags=["Contrôle à distance — abonnés"])
    async def journal_admin(du: str = "", au: str = "", compte_id: str = "", user: dict = Depends(get_current_user)):
        admin(user)
        return await journal(du, au, compte_id)

    @api.get("/cad/pilote/journal", tags=["Contrôle à distance — abonnés"])
    async def journal_pilote(request: Request, du: str = "", au: str = ""):
        # L'abonné ne voit que SES appareils, prises en main du support comprises
        compte = await identifier_pilote(db, request.headers.get(EN_TETE_PILOTE) or "")
        if not compte:
            raise HTTPException(status_code=401, detail="Accès expiré : saisissez un nouveau code WhatsApp.")
        return await journal(du, au, compte["id"])

    # ============================================================ écran des abonnés (administrateur)
    @api.get("/admin/cad/comptes", tags=["Contrôle à distance — abonnés"])
    async def lister(user: dict = Depends(get_current_user)):
        admin(user)
        comptes, appareils, pilotes = await asyncio.gather(
            db.cad_comptes.find({}, {"_id": 0}).sort("cree_le", -1).to_list(2000),
            db.cad_appareils.find({"actif": True}, {"_id": 0, "jeton_h": 0, "empreinte": 0, "ip": 0}).to_list(20000),
            db.cad_pilotes.find({"expire_le": {"$gt": horloge().isoformat()}}, {"_id": 0, "jeton_h": 0, "ip": 0}).to_list(20000))
        aujourdhui = horloge().date()
        for c in comptes:
            c["etat"] = R.etat_compte(c, aujourdhui)
            c["appareils"] = [a for a in appareils if a.get("compte_id") == c["id"]]
            c["pilotes"] = [p for p in pilotes if p.get("compte_id") == c["id"]]     # lot 704 : postes mémorisés
        return {"comptes": comptes}

    @api.post("/admin/cad/comptes", tags=["Contrôle à distance — abonnés"])
    async def creer(d: NouveauCompte, user: dict = Depends(get_current_user)):
        admin(user)
        numero = R.numero(d.telephone)
        if not numero:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp non valable.")
        if await db.cad_comptes.find_one({"telephone": numero}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=409, detail="Ce numéro WhatsApp a déjà un compte.")
        compte = {"id": uuid.uuid4().hex[:12], "nom": R.texte(d.nom, 80), "telephone": numero, "formule": d.formule,
                  "postes_max": d.postes_max, "techniciens_max": d.techniciens_max, "echeance": d.echeance, "statut": "active", "note": R.texte(d.note, 300),
                  "cree_le": horloge().isoformat(), "cree_par": user.get("email")}
        await db.cad_comptes.insert_one(dict(compte))
        return compte

    @api.put("/admin/cad/comptes/{compte_id}", tags=["Contrôle à distance — abonnés"])
    async def modifier(compte_id: str, d: ModificationCompte, user: dict = Depends(get_current_user)):
        admin(user)
        champs = {k: v for k, v in d.model_dump().items() if v is not None}
        r = await db.cad_comptes.update_one({"id": compte_id}, {"$set": {**champs, "modifie_le": horloge().isoformat()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Compte introuvable")
        if champs.get("statut") == "revoquee":
            # Lot 704 : une clé révoquée fait tomber les postes mémorisés ; la rétablir ne les ressuscite pas
            await db.cad_pilotes.delete_many({"compte_id": compte_id})
        return await db.cad_comptes.find_one({"id": compte_id}, {"_id": 0})

    @api.delete("/admin/cad/pilotes/{pilote_id}", tags=["Contrôle à distance — abonnés"])
    async def retirer_pilote(pilote_id: str, user: dict = Depends(get_current_user)):
        admin(user)
        await db.cad_pilotes.delete_one({"id": pilote_id})
        return {"ok": True}

    @api.delete("/admin/cad/appareils/{appareil_id}", tags=["Contrôle à distance — abonnés"])
    async def retirer_appareil(appareil_id: str, user: dict = Depends(get_current_user)):
        admin(user)
        await retirer(appareil_id)
        return {"ok": True}
