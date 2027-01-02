# routes/shumaint_licences.py — Lot 589 : licences et codes d'activation de ShuMaint (voir backend/shumaint_licences.py pour les règles).
#
# Routes de ShuMaint (PUBLIQUES, sans compte : le logiciel n'a pas de session) :
#   GET  /api/shumaint/cle-publique   → partie publique de la clé de signature (embarquée dans ShuMaint) ;
#   POST /api/shumaint/activer        → code d'activation + empreintes → preuve signée ;
#   POST /api/shumaint/renouveler     → preuve précédente → preuve fraîche (ou refus : licence révoquée, échue, poste libéré).
# Routes de l'écran (Paramètres → « 🛠️ ShuMaint — licences et codes d'activation », administrateur) : /api/admin/shumaint-licences…
# Collections : shumaint_licences (une fiche par licence), shumaint_reglages (clé de signature chiffrée).
# SÉCURITÉ : le code n'est jamais gardé (empreinte seule) ni journalisé ; 10 codes faux par adresse IP en 15 minutes → 429 ;
# l'envoi WhatsApp part en ARRIÈRE-PLAN (règle 7) ; une licence ne se supprime pas (révocation).
from __future__ import annotations

import asyncio
import logging
import secrets
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

import shumaint_licences as SL

logger = logging.getLogger("sawali.shumaint")


# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction)
class DemandeActivation(BaseModel):
    code: str = Field(max_length=40)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)


class DemandeRenouvellement(BaseModel):
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)


class EtatPoste(BaseModel):
    """Lot 590 — état du poste transmis par ShuMaint (formule Entreprise) : la preuve signée dit de quelle licence il vient."""
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)
    disques: List[dict] = Field(default_factory=list, max_length=200)
    volumes: List[dict] = Field(default_factory=list, max_length=200)
    sauvegarde: Optional[dict] = None


class NouvelleLicence(BaseModel):
    client: str = Field(min_length=1, max_length=100)
    telephone: str = Field(default="", max_length=20)
    formule: str = Field(pattern="^(basic|pro|entreprise)$")
    mode: str = Field(pattern="^(poste|cle)$")
    postes_max: int = Field(default=1, ge=1, le=SL.POSTES_MAX)
    duree: str = Field(default="an", pattern="^(mois|trimestre|semestre|an)$")
    parc: str = Field(default="", pattern="^(|reseau|multisites)$")     # lot 623 : option Pro / Entreprise
    machines_max: int = Field(default=0, ge=0, le=500)
    note: str = Field(default="", max_length=300)


class ModificationLicence(BaseModel):
    client: Optional[str] = Field(default=None, min_length=1, max_length=100)
    telephone: Optional[str] = Field(default=None, max_length=20)
    formule: Optional[str] = Field(default=None, pattern="^(basic|pro|entreprise)$")
    postes_max: Optional[int] = Field(default=None, ge=1, le=SL.POSTES_MAX)
    echeance: Optional[str] = Field(default=None, max_length=10)
    statut: Optional[str] = Field(default=None, pattern="^(active|revoquee)$")
    note: Optional[str] = Field(default=None, max_length=300)
    parc: Optional[str] = Field(default=None, pattern="^(|reseau|multisites)$")
    machines_max: Optional[int] = Field(default=None, ge=0, le=500)


async def _envoyer_alerte_whatsapp(db, numero: str, texte: str) -> bool:
    """Lot 590 — alerte « disque critique » par la ligne WhatsApp de SAWALI, en texte libre (remise seulement si le client a écrit
    à Liluvine dans les 24 h : sinon l'alerte reste visible dans le tableau des postes). Un numéro en liste noire ne reçoit rien."""
    import httpx
    import liste_noire_wa
    if not numero or await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"https://graph.facebook.com/v21.0/{ligne}/messages", headers={"Authorization": f"Bearer {jeton}"},
                                  json={"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte}})
            return r.status_code == 200
    except Exception as exc:  # noqa: BLE001
        logger.warning("[shumaint] alerte WhatsApp : %s", type(exc).__name__)
        return False


async def _envoyer_code_whatsapp(db, numero: str, code: str, formule: str) -> bool:
    """Code envoyé par la ligne WhatsApp de SAWALI (Liluvine). Lot 724 : d'abord le modèle de la Transmission universelle (notre
    texte), puis le texte libre si la personne a écrit depuis moins de 24 h. Le modèle « authentification » ne sert qu'en DERNIER
    recours : WhatsApp y impose « code de vérification… expire dans 10 minutes », faux pour un code d'activation.
    Un numéro en liste noire ne reçoit rien."""
    import httpx
    import liste_noire_wa
    from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
    if await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    url, entetes = f"https://graph.facebook.com/v21.0/{ligne}/messages", {"Authorization": f"Bearer {jeton}"}
    texte = (f"ShuMaint — votre code d'activation (formule {formule.capitalize()}) : {code}\n"
             "Dans ShuMaint : menu « Abonnement », saisissez ce code puis « Activer ». Ne le communiquez à personne.")

    def par_modele(nom: str, langue: str, composants: list) -> dict:
        return {"messaging_product": "whatsapp", "to": numero, "type": "template",
                "template": {"name": nom, "language": {"code": langue}, "components": composants}}

    essais: List[dict] = []
    transmission = (s.get("liluvine_transmission_modele") or "").strip()
    if transmission:
        valeurs = [date_heure_affichee(datetime.now(timezone.utc)), "Code d'activation ShuMaint", texte_variable(texte)]
        essais.append(par_modele(transmission, (s.get("liluvine_transmission_langue") or "fr").strip() or "fr",
                                 [{"type": "body", "parameters": [{"type": "text", "text": v} for v in valeurs]}]))
    if await fenetre_ouverte(db, numero, datetime.now(timezone.utc)):
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte}})
    otp = (s.get("wa_otp_template") or "").strip()
    if otp:
        langue = (s.get("wa_otp_template_lang") or "fr").strip() or "fr"
        corps = [{"type": "body", "parameters": [{"type": "text", "text": code}]}]
        bouton = {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]}
        essais += [par_modele(otp, langue, corps + [bouton]), par_modele(otp, langue, corps)]
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps_envoi in essais:
            try:
                if (await client.post(url, json=corps_envoi, headers=entetes)).status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[shumaint] envoi du code WhatsApp : %s", type(exc).__name__)
    return False


async def _envoyer_rapport_whatsapp(db, numero: str, texte: str) -> bool:
    """Lot 697 — rapport journalier : texte libre si la fenêtre de 24 h est ouverte, sinon modèle de la Transmission universelle.
    Un numéro en liste noire ne reçoit rien."""
    import httpx
    import liste_noire_wa
    from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
    if await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    essais: List[dict] = []
    if await fenetre_ouverte(db, numero, datetime.now(timezone.utc)):
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte}})
    modele = (s.get("liluvine_transmission_modele") or "").strip()
    if modele:
        valeurs = [date_heure_affichee(datetime.now(timezone.utc)), "Rapport journalier ShuMaint", texte_variable(texte)[:900]]
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "template",
                       "template": {"name": modele, "language": {"code": (s.get("liluvine_transmission_langue") or "fr").strip() or "fr"},
                                    "components": [{"type": "body", "parameters": [{"type": "text", "text": v} for v in valeurs]}]}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps in essais:
            try:
                r = await client.post(f"https://graph.facebook.com/v21.0/{ligne}/messages", json=corps, headers={"Authorization": f"Bearer {jeton}"})
                if r.status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[shumaint] rapport WhatsApp : %s", type(exc).__name__)
    return False


class RapportJournalier(BaseModel):
    """Lot 697 — rapport quotidien d'un poste ; les tâches sont nettoyées par `SL.texte_rapport`."""
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)
    telephone: str = Field(max_length=20)
    taches: List[Dict[str, Any]] = Field(default_factory=list, max_length=40)


class AnalyseReseau(BaseModel):
    """Lot 592 — mesures du sondage réseau d'un poste (formule Entreprise) ; le contenu est nettoyé par `SL.nettoyer_mesures_reseau`."""
    preuve: str = Field(max_length=2000)
    signature: str = Field(max_length=1000)
    empreinte_poste: str = Field(default="", max_length=64)
    empreinte_cle: str = Field(default="", max_length=64)
    machine: str = Field(default="", max_length=80)
    version: str = Field(default="", max_length=20)
    mesures: Dict[str, Any]


async def _interpreter_par_ia(texte: str) -> str:
    """Appel de l'IA (Claude) avec le prompt du sondage réseau. Lève RuntimeError si la clé du serveur est absente."""
    from ia_client import LlmChat, UserMessage, cle_ia
    if not cle_ia("anthropic"):
        raise RuntimeError("cle_absente")
    chat = LlmChat(api_key="", session_id=f"shumaint-reseau-{uuid.uuid4().hex[:8]}", system_message=SL.PROMPT_RESEAU)
    chat = chat.with_model("anthropic", os.environ.get("SHUMAINT_IA_MODELE") or "claude-sonnet-5").with_params(max_tokens=900)
    return str(await chat.send_message(UserMessage(text=texte)))


async def _expliquer_par_ia(texte: str) -> str:
    """Lot 621 — appel de l'IA pour expliquer un processus."""
    from ia_client import LlmChat, UserMessage, cle_ia
    if not cle_ia("anthropic"):
        raise RuntimeError("cle_absente")
    chat = LlmChat(api_key="", session_id=f"shumaint-processus-{uuid.uuid4().hex[:8]}", system_message=SL.PROMPT_PROCESSUS)
    chat = chat.with_model("anthropic", os.environ.get("SHUMAINT_IA_MODELE") or "claude-sonnet-5").with_params(max_tokens=600)
    return str(await chat.send_message(UserMessage(text=texte)))


async def _analyser_demarrage_par_ia(texte: str) -> str:
    """Lot 624 — appel de l'IA pour le temps de démarrage."""
    from ia_client import LlmChat, UserMessage, cle_ia
    if not cle_ia("anthropic"):
        raise RuntimeError("cle_absente")
    chat = LlmChat(api_key="", session_id=f"shumaint-demarrage-{uuid.uuid4().hex[:8]}", system_message=SL.PROMPT_DEMARRAGE)
    chat = chat.with_model("anthropic", os.environ.get("SHUMAINT_IA_MODELE") or "claude-sonnet-5").with_params(max_tokens=900)
    return str(await chat.send_message(UserMessage(text=texte)))


class TarifsShuMaint(BaseModel):
    """Lot 591 — tarifs saisis dans l'écran ; le contenu est nettoyé par `SL.nettoyer_tarifs` (rien n'est cru tel quel)."""
    tarifs: Dict[str, Any]


def setup_shumaint_licences_routes(*, db, api, get_current_user,
                                   envoyer_code: Optional[Callable] = None,
                                   envoyer_alerte: Optional[Callable] = None,
                                   interpreter_reseau: Optional[Callable] = None,
                                   envoyer_rapport: Optional[Callable] = None,
                                   expliquer_processus: Optional[Callable] = None,
                                   analyser_demarrage: Optional[Callable] = None,
                                   horloge: Optional[Callable[[], datetime]] = None) -> None:
    """Branche les routes. `envoyer_code` et `horloge` ne servent qu'aux tests (faux envoi WhatsApp, date choisie)."""
    maintenant = horloge or (lambda: datetime.now(timezone.utc))
    interpreter_demarrage = analyser_demarrage or _analyser_demarrage_par_ia
    envoyer = envoyer_code or (lambda numero, code, formule: _envoyer_code_whatsapp(db, numero, code, formule))
    alerter = envoyer_alerte or (lambda numero, texte: _envoyer_alerte_whatsapp(db, numero, texte))
    echecs: Dict[str, List[float]] = {}          # codes faux par adresse IP (mémoire du serveur)
    etat = {"cle": None}                          # clé de signature gardée en mémoire après la première lecture
    verrou_cle = asyncio.Lock()

    async def index_prets() -> None:
        """Index créés au premier besoin (une seule fois) : une licence par identifiant, un code par licence (règle 7)."""
        if etat.get("index"):
            return
        etat["index"] = True
        try:
            await asyncio.gather(db.shumaint_licences.create_index("id", unique=True, name="ux_shumaint_id"),
                                 db.shumaint_licences.create_index("code_h", unique=True, name="ux_shumaint_code"))
        except Exception as exc:  # noqa: BLE001 — un index déjà là ou refusé ne bloque jamais une activation
            logger.warning("[shumaint] index : %s", type(exc).__name__)

    def admin(user: dict) -> None:
        if user.get("role") not in ("admin", "super_admin"):
            raise HTTPException(status_code=403, detail="Réservé aux administrateurs")

    def ip_de(request: Request) -> str:
        transmis = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        return (transmis or (request.client.host if request.client else "") or "")[:60]

    def trop_d_echecs(ip: str) -> bool:
        limite = time.time() - SL.FENETRE_ESSAIS_MIN * 60
        echecs[ip] = [t for t in echecs.get(ip, []) if t > limite]
        return len(echecs[ip]) >= SL.ESSAIS_MAX

    async def cle():
        """Clé de signature : lue en base, ou FABRIQUÉE au premier besoin (une seule fois, sous verrou)."""
        if etat["cle"] is not None:
            return etat["cle"]
        async with verrou_cle:
            if etat["cle"] is None:
                doc = await db.shumaint_reglages.find_one({"id": "cle"}, {"_id": 0})
                lue = SL.lire_cle((doc or {}).get("cle_chiffree"))
                if lue is None:
                    if doc and doc.get("cle_chiffree"):
                        # Clé présente mais illisible : on ne la remplace JAMAIS en silence (les ShuMaint déjà livrés n'auraient plus la bonne clé publique)
                        raise HTTPException(status_code=503, detail="Clé de signature ShuMaint illisible (secret du serveur modifié)")
                    chiffree = SL.generer_cle_chiffree()
                    await db.shumaint_reglages.update_one({"id": "cle"}, {"$setOnInsert": {"id": "cle", "cle_chiffree": chiffree,
                                                          "cree_le": maintenant().isoformat()}}, upsert=True)
                    doc = await db.shumaint_reglages.find_one({"id": "cle"}, {"_id": 0})
                    lue = SL.lire_cle(doc.get("cle_chiffree"))
                etat["cle"] = lue
        return etat["cle"]

    async def preuve_pour(licence: dict, empreinte: str) -> dict:
        texte = SL.texte_preuve(licence=licence["id"], formule=licence["formule"], mode=licence["mode"], empreinte=empreinte,
                                echeance=licence["echeance"], emise=maintenant())
        return {"preuve": texte, "signature": SL.signer(texte, await cle()), "formule": licence["formule"],
                "mode": licence["mode"], "echeance": licence["echeance"]}

    async def noter_activation(licence: dict, empreinte: str, d, ip: str) -> None:
        activations = SL.activation_maj(licence.get("activations") or [], empreinte=empreinte, machine=SL.nettoyer_texte(d.machine, 60),
                                        version=SL.nettoyer_texte(d.version, 20), ip=ip, maintenant=maintenant())
        await db.shumaint_licences.update_one({"id": licence["id"]}, {"$set": {"activations": activations}})

    # ============================================================ routes de ShuMaint (publiques)
    @api.get("/shumaint/cle-publique", tags=["ShuMaint"])
    async def lire_cle_publique():
        """Partie PUBLIQUE de la clé de signature : sans danger à publier, c'est elle que ShuMaint embarque."""
        return SL.cle_publique(await cle())

    @api.post("/shumaint/activer", tags=["ShuMaint"])
    async def activer(d: DemandeActivation, request: Request):
        await index_prets()
        ip = ip_de(request)
        if trop_d_echecs(ip):
            raise HTTPException(status_code=429, detail=f"Trop d'essais depuis ce poste : réessayez dans {SL.FENETRE_ESSAIS_MIN} minutes.")
        code = SL.normaliser_code(d.code)
        licence = await db.shumaint_licences.find_one({"code_h": SL.empreinte_code(code)}, {"_id": 0}) if code else None
        if not licence:
            echecs.setdefault(ip, []).append(time.time())
            raise HTTPException(status_code=404, detail="Code d'activation inconnu. Vérifiez la saisie (12 caractères).")
        empreinte, erreur, message = SL.decider_activation(licence, empreinte_poste=d.empreinte_poste, empreinte_cle=d.empreinte_cle,
                                                           aujourdhui=maintenant().date())
        if empreinte is None:
            raise HTTPException(status_code=409, detail={"code": erreur, "message": message})
        await noter_activation(licence, empreinte, d, ip)
        logger.info("[shumaint] activation de la licence %s (%s, %s)", licence["id"], licence["formule"], licence["mode"])
        return await preuve_pour(licence, empreinte)

    @api.post("/shumaint/renouveler", tags=["ShuMaint"])
    async def renouveler(d: DemandeRenouvellement, request: Request):
        """ShuMaint présente sa preuve précédente (signée par nous) : on rend une preuve fraîche si la licence tient toujours."""
        champs = SL.lire_preuve(d.preuve)
        if not champs or not SL.signature_valide(d.preuve, d.signature, await cle()):
            raise HTTPException(status_code=401, detail="Preuve d'abonnement refusée.")
        # Le poste (ou la clé) qui demande doit être celui de la preuve
        actuelle = d.empreinte_cle if champs["mode"] == "cle" else d.empreinte_poste
        if actuelle != champs["empreinte"]:
            raise HTTPException(status_code=409, detail={"code": "autre_support", "message": "Cette preuve appartient à un autre poste ou à une autre clé USB."})
        licence = await db.shumaint_licences.find_one({"id": champs["licence"]}, {"_id": 0})
        if not licence or not any(a.get("empreinte") == actuelle for a in (licence.get("activations") or [])):
            raise HTTPException(status_code=409, detail={"code": "liberee", "message": "Ce poste n'est plus rattaché à la licence. Saisissez de nouveau un code d'activation."})
        etat_l = SL.etat_licence(licence, maintenant().date())
        if etat_l != "active":
            message = "Cette licence a été désactivée." if etat_l == "revoquee" else f"Cette licence est arrivée à échéance le {licence.get('echeance')}."
            raise HTTPException(status_code=409, detail={"code": etat_l, "message": message})
        await noter_activation(licence, actuelle, d, ip_de(request))
        return await preuve_pour(licence, actuelle)

    # ============================================================ lot 590 : état des postes (formule Entreprise)
    async def alerter_en_fond(licence_id: str, empreinte: str, telephone: str, texte: str) -> None:
        """Alerte WhatsApp en arrière-plan (règle 7) : le résultat est rangé sur la fiche du poste."""
        try:
            ok = bool(await alerter(telephone, texte))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[shumaint] alerte : %s", type(exc).__name__)
            ok = False
        await db.shumaint_postes.update_one({"licence": licence_id, "empreinte": empreinte}, {"$set": {"alerte_envoi": "envoye" if ok else "echec"}})

    @api.post("/shumaint/etat-poste", tags=["ShuMaint"])
    async def etat_poste(d: EtatPoste, request: Request):
        """ShuMaint (formule Entreprise) transmet la santé de ses disques, la place libre et sa dernière sauvegarde.
        Mêmes contrôles que le renouvellement : preuve signée par nous, bon poste, licence active. Rien d'autre n'est accepté."""
        champs = SL.lire_preuve(d.preuve)
        if not champs or not SL.signature_valide(d.preuve, d.signature, await cle()):
            raise HTTPException(status_code=401, detail="Preuve d'abonnement refusée.")
        actuelle = d.empreinte_cle if champs["mode"] == "cle" else d.empreinte_poste
        if actuelle != champs["empreinte"]:
            raise HTTPException(status_code=409, detail={"code": "autre_support", "message": "Cette preuve appartient à un autre poste ou à une autre clé USB."})
        licence = await db.shumaint_licences.find_one({"id": champs["licence"]}, {"_id": 0})
        if not licence or not any(a.get("empreinte") == actuelle for a in (licence.get("activations") or [])):
            raise HTTPException(status_code=409, detail={"code": "liberee", "message": "Ce poste n'est plus rattaché à la licence."})
        if SL.etat_licence(licence, maintenant().date()) != "active":
            raise HTTPException(status_code=409, detail={"code": "inactive", "message": "Cette licence n'est plus active."})
        if licence.get("formule") != "entreprise":
            raise HTTPException(status_code=403, detail="Le suivi des postes fait partie de la formule Entreprise.")
        if not etat.get("index_postes"):
            etat["index_postes"] = True
            try:
                await db.shumaint_postes.create_index([("licence", 1), ("empreinte", 1)], unique=True, name="ux_shumaint_poste")
            except Exception as exc:  # noqa: BLE001
                logger.warning("[shumaint] index des postes : %s", type(exc).__name__)
        propre = SL.nettoyer_etat(d.disques, d.volumes, d.sauvegarde)
        # Clé USB : un même support passe de poste en poste ; on garde une fiche par machine (le nom déclaré sert d'indice)
        machine = SL.nettoyer_texte(d.machine, 60)
        identite = actuelle if champs["mode"] == "poste" else f"{actuelle}:{machine}"
        avant = await db.shumaint_postes.find_one({"licence": licence["id"], "empreinte": identite}, {"_id": 0}) or {}
        critiques = SL.cles_critiques(propre["disques"])
        nouveaux = [c for c in critiques if c not in (avant.get("critiques") or [])]
        fiche = {"licence": licence["id"], "empreinte": identite, "machine": machine, "version": SL.nettoyer_texte(d.version, 20),
                 "ip": ip_de(request), "recu_le": maintenant().isoformat(), "verdict": SL.pire_verdict(propre["disques"]),
                 "libre_mini": SL.libre_mini(propre["volumes"]), "critiques": critiques, **propre}
        if nouveaux:
            fiche["alerte_le"] = maintenant().isoformat()
            fiche["alerte_envoi"] = "en_cours" if licence.get("telephone") else "sans_numero"
        await db.shumaint_postes.update_one({"licence": licence["id"], "empreinte": identite}, {"$set": fiche}, upsert=True)
        if nouveaux and licence.get("telephone"):
            asyncio.create_task(alerter_en_fond(licence["id"], identite, licence["telephone"],
                                                SL.texte_alerte(licence.get("client") or "", machine, propre["disques"])))
        return {"ok": True, "verdict": fiche["verdict"]}

    @api.get("/admin/shumaint-postes", tags=["ShuMaint"])
    async def lire_postes(user: dict = Depends(get_current_user)):
        """Tableau de suivi du parc : une ligne par poste. Deux lectures EN PARALLÈLE (postes, licences), regroupées en mémoire (règle 7)."""
        admin(user)
        postes, licences, machines = await asyncio.gather(
            db.shumaint_postes.find({}, {"_id": 0, "ip": 0}).sort("recu_le", -1).to_list(2000),
            db.shumaint_licences.find({}, {"_id": 0, "id": 1, "client": 1}).to_list(5000),
            db.shumaint_machines.find({}, {"_id": 0, "id": 1, "empreinte": 1}).to_list(5000))
        fiches = {m.get("empreinte"): m["id"] for m in machines}
        clients = {l["id"]: l.get("client") or "" for l in licences}
        for p in postes:
            p["client"] = clients.get(p.get("licence"), "")
            p["machine_id"] = fiches.get(p.pop("empreinte", None), "")
        return {"postes": postes}

    # ============================================================ lot 697 : rapport journalier par WhatsApp (Pro et Entreprise)
    @api.post("/shumaint/rapport-journalier", tags=["ShuMaint"])
    async def rapport_journalier(d: RapportJournalier):
        """Le poste donne le numéro réglé chez lui et la liste des tâches ; SAWALI compose et envoie. Preuve signée exigée, envois plafonnés."""
        licence = await licence_entreprise(d, "Le rapport par WhatsApp fait partie des formules Pro et Entreprise.", SL.FORMULES_RAPPORT)
        numero = SL.numero_rapport(d.telephone)
        if not numero:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp non valable.")
        jour = maintenant().date().isoformat()
        empreinte = d.empreinte_cle or d.empreinte_poste
        du_jour = await db.shumaint_envois_wa.find({"licence": licence["id"], "jour": jour}, {"_id": 0}).to_list(SL.RAPPORTS_PAR_LICENCE_JOUR + 1)
        autres = {e.get("numero") for e in du_jour}
        if (len(du_jour) >= SL.RAPPORTS_PAR_LICENCE_JOUR or sum(1 for e in du_jour if e.get("empreinte") == empreinte) >= SL.RAPPORTS_PAR_POSTE_JOUR
                or (numero not in autres and len(autres) >= SL.NUMEROS_PAR_LICENCE_JOUR)):
            raise HTTPException(status_code=429, detail="Trop de rapports envoyés aujourd'hui pour cette licence : réessayez demain.")
        # L'essai est compté AVANT l'envoi : un échec répété ne doit pas contourner le plafond
        await db.shumaint_envois_wa.insert_one({"licence": licence["id"], "empreinte": empreinte, "numero": numero, "jour": jour,
                                                "le": maintenant().isoformat()})
        envoi = envoyer_rapport or (lambda n, t: _envoyer_rapport_whatsapp(db, n, t))
        if not await envoi(numero, SL.texte_rapport(licence.get("client") or "", d.machine, d.taches)):
            raise HTTPException(status_code=502, detail="WhatsApp n'a pas accepté le message. Vérifiez le numéro, ou écrivez d'abord à Liluvine depuis ce téléphone.")
        return {"ok": True}

    # ============================================================ lot 592 : sondage réseau interprété par l'IA (formule Entreprise)
    interpreter = interpreter_reseau or _interpreter_par_ia
    analyses: Dict[str, List[float]] = {}       # heures des analyses par licence (mémoire du serveur) : plafond par heure

    async def licence_entreprise(d: AnalyseReseau, refus: str, formules: tuple = ("entreprise",)) -> dict:
        """Contrôles communs aux appels à l'IA : preuve signée par nous, bon poste, licence active, formule Entreprise."""
        champs = SL.lire_preuve(d.preuve)
        if not champs or not SL.signature_valide(d.preuve, d.signature, await cle()):
            raise HTTPException(status_code=401, detail="Preuve d'abonnement refusée.")
        actuelle = d.empreinte_cle if champs["mode"] == "cle" else d.empreinte_poste
        if actuelle != champs["empreinte"]:
            raise HTTPException(status_code=409, detail={"code": "autre_support", "message": "Cette preuve appartient à un autre poste ou à une autre clé USB."})
        licence = await db.shumaint_licences.find_one({"id": champs["licence"]}, {"_id": 0})
        if not licence or not any(a.get("empreinte") == actuelle for a in (licence.get("activations") or [])):
            raise HTTPException(status_code=409, detail={"code": "liberee", "message": "Ce poste n'est plus rattaché à la licence."})
        if SL.etat_licence(licence, maintenant().date()) != "active":
            raise HTTPException(status_code=409, detail={"code": "inactive", "message": "Cette licence n'est plus active."})
        if licence.get("formule") not in formules:
            raise HTTPException(status_code=403, detail=refus)
        return licence

    demarrages: Dict[str, List[float]] = {}

    @api.post("/shumaint/analyse-demarrage", tags=["ShuMaint"])
    async def analyse_demarrage(d: AnalyseReseau):
        """Lot 624 — temps de démarrage de Windows : avis de l'IA, formules Pro et Entreprise ; rien n'est gardé en base."""
        licence = await licence_entreprise(d, "L'analyse du démarrage par l'IA fait partie des formules Pro et Entreprise.", SL.FORMULES_DEMARRAGE)
        texte = SL.texte_demarrage(d.mesures)
        if not texte:
            raise HTTPException(status_code=422, detail="Aucune mesure de démarrage exploitable.")
        limite = time.time() - 3600
        faites = [t for t in demarrages.get(licence["id"], []) if t > limite]
        if len(faites) >= SL.ANALYSES_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop d'analyses demandées pour cette licence : réessayez dans une heure.")
        demarrages[licence["id"]] = faites + [time.time()]
        try:
            reponse = await asyncio.wait_for(interpreter_demarrage(texte), timeout=70)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail="L'analyse a pris trop de temps : réessayez.")
        except Exception as exc:  # noqa: BLE001 — clé absente ou IA en panne : le rapport local reste complet
            logger.warning("[shumaint] analyse du démarrage : %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="L'analyse par l'IA est indisponible pour le moment. Le rapport reste valable.")
        return {"interpretation": str(reponse or "").strip()[:4000]}

    @api.post("/shumaint/analyse-reseau", tags=["ShuMaint"])
    async def analyse_reseau(d: AnalyseReseau):
        """ShuMaint (formule Entreprise) envoie les mesures de son sondage réseau ; l'IA en donne l'interprétation.
        Mêmes contrôles que le suivi des postes : preuve signée par nous, bon poste, licence active, formule Entreprise."""
        licence = await licence_entreprise(d, "L'interprétation du sondage réseau fait partie de la formule Entreprise.")
        propre = SL.nettoyer_mesures_reseau(d.mesures)
        if not SL.mesures_suffisantes(propre):
            raise HTTPException(status_code=422, detail="Aucune mesure exploitable : relancez le sondage réseau.")
        # Plafond par licence : l'IA a un coût, et un poste n'a pas besoin de douze analyses par heure
        limite = time.time() - 3600
        faites = [t for t in analyses.get(licence["id"], []) if t > limite]
        if len(faites) >= SL.ANALYSES_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop d'analyses demandées pour cette licence : réessayez dans une heure.")
        analyses[licence["id"]] = faites + [time.time()]
        try:
            texte = await asyncio.wait_for(interpreter(SL.texte_mesures_reseau(propre)), timeout=70)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail="L'interprétation a pris trop de temps : réessayez.")
        except Exception as exc:  # noqa: BLE001 — clé absente, service de l'IA en panne : le sondage local reste valable
            logger.warning("[shumaint] interprétation réseau : %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="L'interprétation par l'IA est indisponible pour le moment. Les mesures et les constats de ShuMaint restent valables.")
        logger.info("[shumaint] sondage réseau interprété pour la licence %s", licence["id"])
        return {"interpretation": str(texte or "").strip()[:4000]}

    # ============================================================ lot 621 : un processus expliqué par l'IA (formule Entreprise)
    expliquer = expliquer_processus or _expliquer_par_ia
    explications: Dict[str, List[float]] = {}

    @api.post("/shumaint/analyse-processus", tags=["ShuMaint"])
    async def analyse_processus(d: AnalyseReseau):
        """`mesures` porte les faits relevés sur UN processus ; rien n'est gardé en base."""
        licence = await licence_entreprise(d, "L'explication par l'IA fait partie de la formule Entreprise.")
        texte = SL.texte_processus(d.mesures)
        if not texte:
            raise HTTPException(status_code=422, detail="Aucun processus à expliquer.")
        limite = time.time() - 3600
        faites = [t for t in explications.get(licence["id"], []) if t > limite]
        if len(faites) >= SL.EXPLICATIONS_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Trop d'explications demandées pour cette licence : réessayez dans une heure.")
        explications[licence["id"]] = faites + [time.time()]
        try:
            reponse = await asyncio.wait_for(expliquer(texte), timeout=45)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail="L'explication a pris trop de temps : réessayez.")
        except Exception as exc:  # noqa: BLE001 — clé absente ou IA en panne : la fiche locale reste valable
            logger.warning("[shumaint] explication de processus : %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="L'explication par l'IA est indisponible pour le moment.")
        return {"interpretation": str(reponse or "").strip()[:3000]}

    # ============================================================ lot 591 : tarifs des formules et des mises à niveau
    cache_tarifs = {"t": 0.0, "valeur": None}     # la route publique est lue par chaque ShuMaint : réponse gardée 60 s (règle 7)

    async def tarifs_en_base() -> dict:
        doc = await db.shumaint_reglages.find_one({"id": "tarifs"}, {"_id": 0})
        return SL.nettoyer_tarifs((doc or {}).get("tarifs"))

    @api.get("/shumaint/tarifs", tags=["ShuMaint"])
    async def tarifs_publics():
        """Route PUBLIQUE lue par ShuMaint : prix de chaque formule et de chaque mise à niveau. Aucune donnée de client."""
        if cache_tarifs["valeur"] is None or time.time() - cache_tarifs["t"] > 60:
            cache_tarifs["valeur"], cache_tarifs["t"] = await tarifs_en_base(), time.time()
        return cache_tarifs["valeur"]

    @api.get("/admin/shumaint-tarifs", tags=["ShuMaint"])
    async def lire_tarifs(user: dict = Depends(get_current_user)):
        admin(user)
        doc = await db.shumaint_reglages.find_one({"id": "tarifs"}, {"_id": 0})
        return {"tarifs": SL.nettoyer_tarifs((doc or {}).get("tarifs")), "modifie_le": (doc or {}).get("modifie_le"),
                "periodes": list(SL.DUREES_JOURS), "devises": list(SL.DEVISES), "mises_a_niveau": list(SL.MISES_A_NIVEAU)}

    @api.put("/admin/shumaint-tarifs", tags=["ShuMaint"])
    async def ecrire_tarifs(d: TarifsShuMaint, user: dict = Depends(get_current_user)):
        """Enregistre les tarifs. Ils sont visibles dans ShuMaint une minute plus tard au plus (cache de la route publique)."""
        admin(user)
        tarifs = SL.nettoyer_tarifs(d.tarifs)
        refus = SL.tarifs_coherents(tarifs)
        if refus:
            raise HTTPException(status_code=422, detail=refus)
        await db.shumaint_reglages.update_one({"id": "tarifs"}, {"$set": {"id": "tarifs", "tarifs": tarifs, "modifie_le": maintenant().isoformat(),
                                                                         "modifie_par": str(user.get("email") or user.get("id") or "")[:120]}}, upsert=True)
        cache_tarifs["valeur"] = None
        return {"tarifs": tarifs}

    # ============================================================ routes de l'écran (administrateur)
    async def envoyer_en_fond(licence_id: str, telephone: str, code: str, formule: str) -> None:
        """Envoi WhatsApp en arrière-plan : le résultat est rangé sur la fiche (jamais le code)."""
        try:
            ok = bool(await envoyer(telephone, code, formule))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[shumaint] envoi du code : %s", type(exc).__name__)
            ok = False
        await db.shumaint_licences.update_one({"id": licence_id}, {"$set": {"envoi": "envoye" if ok else "echec"}})

    def verifier_parc(formule: str, parc: str, machines: int) -> None:
        """Lot 623 : « Réseau local » et « Multisites » s'ajoutent à Pro ou Entreprise, avec un nombre maximal de machines."""
        if parc and formule not in ("pro", "entreprise"):
            raise HTTPException(status_code=422, detail="Réseau local et Multisites demandent la formule Pro ou Entreprise.")
        if parc and machines < 1:
            raise HTTPException(status_code=422, detail="Indiquez le nombre maximal de machines.")

    def numero_whatsapp(saisie: str) -> str:
        """Numéro en chiffres ; 8 chiffres = Burkina Faso (226 ajouté). Vide si la saisie n'est pas un numéro."""
        chiffres = "".join(c for c in str(saisie or "") if c.isdigit())
        if len(chiffres) == 8:
            chiffres = "226" + chiffres
        return chiffres if 10 <= len(chiffres) <= 15 else ""

    async def liste() -> dict:
        jour = maintenant().date()
        lignes = [SL.fiche_publique(l, jour) async for l in db.shumaint_licences.find({}, {"_id": 0}).sort("cree_le", -1)]
        return {"licences": lignes, "formules": list(SL.FORMULES), "modes": list(SL.MODES), "durees": list(SL.DUREES_JOURS)}

    @api.get("/admin/shumaint-licences", tags=["ShuMaint"])
    async def lire(user: dict = Depends(get_current_user)):
        admin(user)
        return await liste()

    @api.post("/admin/shumaint-licences", tags=["ShuMaint"])
    async def creer(d: NouvelleLicence, user: dict = Depends(get_current_user)):
        """Crée la licence et rend le code d'activation UNE SEULE FOIS ; envoi au client par WhatsApp si un numéro est donné."""
        admin(user)
        await index_prets()
        verifier_parc(d.formule, d.parc, d.machines_max)
        telephone = numero_whatsapp(d.telephone)
        if d.telephone.strip() and not telephone:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide (8 chiffres au Burkina Faso, ou numéro complet avec l'indicatif).")
        code = SL.generer_code()
        licence = {"id": "SML-" + secrets.token_hex(5).upper(), "client": SL.nettoyer_texte(d.client, 100), "telephone": telephone,
                   "formule": d.formule, "mode": d.mode, "postes_max": d.postes_max, "parc": d.parc, "machines_max": d.machines_max if d.parc else 0, "echeance": SL.echeance_depuis(d.duree, maintenant().date()),
                   "statut": "active", "code_h": SL.empreinte_code(code), "code_masque": SL.code_masque(code), "activations": [],
                   "note": SL.nettoyer_texte(d.note, 300), "envoi": "en_cours" if telephone else "sans_numero",
                   "cree_le": maintenant().isoformat(), "cree_par": user.get("email") or user.get("name") or user.get("id")}
        await db.shumaint_licences.insert_one(dict(licence))
        if telephone:
            asyncio.create_task(envoyer_en_fond(licence["id"], telephone, code, d.formule))
        return {"code": code, "licence": SL.fiche_publique(licence, maintenant().date())}

    @api.post("/admin/shumaint-licences/{licence_id}/nouveau-code", tags=["ShuMaint"])
    async def nouveau_code(licence_id: str, user: dict = Depends(get_current_user)):
        """Remplace le code d'activation (l'ancien cesse de fonctionner ; les postes déjà activés ne sont pas touchés)."""
        admin(user)
        licence = await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0})
        if not licence:
            raise HTTPException(status_code=404, detail="Licence introuvable")
        code = SL.generer_code()
        telephone = licence.get("telephone") or ""
        await db.shumaint_licences.update_one({"id": licence_id}, {"$set": {"code_h": SL.empreinte_code(code), "code_masque": SL.code_masque(code),
                                                                             "envoi": "en_cours" if telephone else "sans_numero"}})
        if telephone:
            asyncio.create_task(envoyer_en_fond(licence_id, telephone, code, licence["formule"]))
        return {"code": code, "licence": SL.fiche_publique(await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0}), maintenant().date())}

    @api.put("/admin/shumaint-licences/{licence_id}", tags=["ShuMaint"])
    async def modifier(licence_id: str, d: ModificationLicence, user: dict = Depends(get_current_user)):
        """Modifie la fiche (formule, postes, échéance, état…). Le MODE (poste / clé USB) ne change pas après la création."""
        admin(user)
        licence = await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0})
        if not licence:
            raise HTTPException(status_code=404, detail="Licence introuvable")
        champs = {}
        parc = licence.get("parc", "") if d.parc is None else d.parc
        machines = int(licence.get("machines_max") or 0) if d.machines_max is None else d.machines_max
        verifier_parc(d.formule or licence.get("formule"), parc, machines)
        if d.parc is not None or d.machines_max is not None:
            champs["parc"], champs["machines_max"] = parc, machines if parc else 0
        if d.client is not None:
            champs["client"] = SL.nettoyer_texte(d.client, 100)
        if d.telephone is not None:
            telephone = numero_whatsapp(d.telephone)
            if d.telephone.strip() and not telephone:
                raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide.")
            champs["telephone"] = telephone
        if d.formule is not None:
            champs["formule"] = d.formule
        if d.postes_max is not None:
            if d.postes_max < len(licence.get("activations") or []):
                raise HTTPException(status_code=409, detail="Moins de places que de postes déjà activés : libérez d'abord des postes.")
            champs["postes_max"] = d.postes_max
        if d.echeance is not None:
            if not SL.date_valide(d.echeance):
                raise HTTPException(status_code=422, detail="Date d'échéance invalide (AAAA-MM-JJ).")
            champs["echeance"] = d.echeance
        if d.statut is not None:
            champs["statut"] = d.statut
        if d.note is not None:
            champs["note"] = SL.nettoyer_texte(d.note, 300)
        if champs:
            champs.update({"maj_le": maintenant().isoformat(), "maj_par": user.get("email") or user.get("name") or user.get("id")})
            await db.shumaint_licences.update_one({"id": licence_id}, {"$set": champs})
        return SL.fiche_publique(await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0}), maintenant().date())

    @api.delete("/admin/shumaint-licences/{licence_id}/activations/{empreinte}", tags=["ShuMaint"])
    async def liberer(licence_id: str, empreinte: str, user: dict = Depends(get_current_user)):
        """Libère un poste (ou une clé USB) : sa place redevient disponible ; son prochain renouvellement sera refusé."""
        admin(user)
        resultat = await db.shumaint_licences.update_one({"id": licence_id}, {"$pull": {"activations": {"empreinte": empreinte}}})
        if not resultat.matched_count:
            raise HTTPException(status_code=404, detail="Licence introuvable")
        return SL.fiche_publique(await db.shumaint_licences.find_one({"id": licence_id}, {"_id": 0}), maintenant().date())

